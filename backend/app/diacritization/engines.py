"""Diacritization engine adapters.

Each engine turns undiacritized Arabic into vocalized text and, when the library exposes
it, a ranked list of alternative readings per word. Engines are loaded lazily (CAMeL BERT
and Shakkala take a few seconds and several hundred MB of RAM) and fail soft: when a
library or its model data is missing, `available()` is False and the API says so.

Integrated engines (actually wired in and tested):
  * camel-bert-{msa,glf,egy,lev}  CAMeL Tools BERT unfactored disambiguator (camel_diac -d bert)
  * camel-mle-{msa,egy}           CAMeL Tools MLE disambiguator (camel_diac default)
  * mishkal                       Mishkal rule/dictionary based vocalizer
  * shakkala                      Shakkala RNN (optional extra, needs TensorFlow + tf_keras)
"""
from __future__ import annotations

import logging
import os
import threading
import time
import unicodedata
import warnings
from dataclasses import dataclass, field

from .arabic import clean_gloss, has_arabic, strip_diacritics

log = logging.getLogger(__name__)
warnings.filterwarnings("ignore", category=SyntaxWarning)


LOW_MEMORY_REASON = ("disabled on this server (LOW_MEMORY=true): this model needs more memory than the server has")


def low_memory() -> bool:
    from ..config import get_settings
    return get_settings().low_memory


@dataclass
class WordReading:
    diac: str                       # vocalized form
    score: float | None = None      # engine score / probability when available
    lemma: str | None = None
    pos: str | None = None
    gloss: str | None = None        # English gloss (CAMeL only)


@dataclass
class TokenResult:
    source: str                     # token as given
    diac: str                       # chosen vocalization (may equal source when unknown)
    known: bool = True              # False when the engine had no analysis for the token
    alternatives: list[WordReading] = field(default_factory=list)


@dataclass
class EngineOutput:
    engine: str
    text: str
    tokens: list[TokenResult]
    elapsed_ms: int


class Engine:
    name = "base"
    label = "Base engine"
    variety = "msa"                 # msa | glf | egy | lev | mixed
    kind = "integrated"

    def available(self) -> tuple[bool, str | None]:
        raise NotImplementedError

    def diacritize(self, text: str) -> EngineOutput:
        raise NotImplementedError


# --------------------------------------------------------------------------- CAMeL Tools
class _CamelBase(Engine):
    _lock = threading.Lock()
    _cache: dict[str, object] = {}

    def __init__(self, variety: str, top: int = 8):
        self.variety = variety
        self.top = top

    def _load(self):
        raise NotImplementedError

    def _model(self):
        with self._lock:
            if self.name not in self._cache:
                self._cache[self.name] = self._load()
            return self._cache[self.name]

    component, dataset = "", ""

    def available(self):
        """Cheap check (no model loading): library importable and model data present on disk."""
        if low_memory():
            return False, LOW_MEMORY_REASON
        try:
            from camel_tools.data import CATALOGUE
            path = CATALOGUE.get_dataset(self.component, self.dataset).path
            if path.exists() and any(path.iterdir()):
                return True, None
        except Exception:
            pass
        return False, f"CAMeL Tools or its model data is missing — run: camel_data -i {self.data_package}"

    def loaded(self) -> bool:
        return self.name in self._cache

    def diacritize(self, text: str) -> EngineOutput:
        from camel_tools.tokenizers.word import simple_word_tokenize

        t0 = time.time()
        model = self._model()
        toks = simple_word_tokenize(strip_diacritics(text))
        out: list[TokenResult] = []
        for dw in model.disambiguate(toks):
            alts, seen = [], set()
            for sa in dw.analyses:
                a = sa.analysis
                d = unicodedata.normalize("NFC", a.get("diac") or dw.word)
                lex = unicodedata.normalize("NFC", a.get("lex") or "") or None
                key = (d, lex, a.get("gloss"))
                if key in seen:
                    continue
                seen.add(key)
                alts.append(WordReading(diac=d, score=round(float(sa.score), 4), lemma=lex,
                                        pos=a.get("pos"), gloss=clean_gloss(a.get("gloss")) or a.get("gloss")))
            known = bool(alts) and alts[0].gloss != "NO_ANALYSIS"
            alts = [a for a in alts if a.gloss != "NO_ANALYSIS"]
            chosen = alts[0].diac if (alts and known) else dw.word
            out.append(TokenResult(source=dw.word, diac=chosen, known=known and has_arabic(dw.word),
                                   alternatives=alts))
        return EngineOutput(self.name, " ".join(t.diac for t in out), out, int((time.time() - t0) * 1000))


class CamelBert(_CamelBase):
    kind = "integrated"

    def __init__(self, variety: str = "msa", top: int = 8):
        super().__init__(variety, top)
        self.name = f"camel-bert-{variety}"
        self.label = f"CAMeL Tools BERT ({variety.upper()})"
        self.data_package = f"disambig-bert-unfactored-{variety}"
        self.component, self.dataset = "DisambigBertUnfactored", variety

    def _load(self):
        from camel_tools.disambig.bert import BERTUnfactoredDisambiguator
        return BERTUnfactoredDisambiguator.pretrained(self.variety, top=self.top, use_gpu=False)


class CamelMLE(_CamelBase):
    def __init__(self, variety: str = "msa", top: int = 8):
        super().__init__(variety, top)
        self.name = f"camel-mle-{variety}"
        self.label = f"CAMeL Tools MLE ({variety.upper()})"
        self.data_package = f"disambig-mle-calima-{variety}-r13"
        self.component, self.dataset = "DisambigMLE", f"calima-{variety}-r13"

    def _load(self):
        from camel_tools.disambig.mle import MLEDisambiguator
        return MLEDisambiguator.pretrained(f"calima-{self.variety}-r13", top=self.top)


# --------------------------------------------------------------------------- Mishkal
class Mishkal(Engine):
    """Mishkal keeps SQLite connections bound to the thread that created them, so every call
    runs on one dedicated worker thread (the web server handles requests on many threads)."""
    name = "mishkal"
    label = "Mishkal"
    variety = "msa"
    _executor = None
    _vocalizer = None

    @classmethod
    def _pool(cls):
        if cls._executor is None:
            from concurrent.futures import ThreadPoolExecutor
            cls._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mishkal")
        return cls._executor

    @classmethod
    def _run(cls, text: str):
        if cls._vocalizer is None:
            import mishkal.tashkeel as tk
            cls._vocalizer = tk.TashkeelClass()
        return cls._vocalizer.tashkeel_ouput_html_suggest(text)

    def available(self):
        import importlib.util
        if importlib.util.find_spec("mishkal") is None:
            return False, "mishkal not installed (pip install mishkal)"
        return True, None

    def diacritize(self, text: str) -> EngineOutput:
        t0 = time.time()
        rows = self._pool().submit(self._run, strip_diacritics(text)).result(timeout=60)
        out = []
        for r in rows:
            chosen = unicodedata.normalize("NFC", (r.get("chosen") or "").strip())
            if not chosen:
                continue
            src = strip_diacritics(chosen)
            sugg = [unicodedata.normalize("NFC", s) for s in (r.get("suggest") or "").split(";") if s]
            alts = [WordReading(diac=chosen)] + [WordReading(diac=s) for s in sugg if s != chosen]
            out.append(TokenResult(source=src, diac=chosen, known=bool(sugg) or chosen != src, alternatives=alts))
        return EngineOutput(self.name, " ".join(t.diac for t in out), out, int((time.time() - t0) * 1000))


# --------------------------------------------------------------------------- Shakkala
class Shakkala(Engine):
    name = "shakkala"
    label = "Shakkala (RNN)"
    variety = "msa"
    kind = "optional"
    _lock = threading.Lock()
    _state = None

    def _model(self):
        with self._lock:
            if Shakkala._state is None:
                os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
                os.environ.setdefault("TF_USE_LEGACY_KERAS", "1")
                from shakkala import Shakkala as _S
                sh = _S(version=3)
                model, _graph = sh.get_model()
                Shakkala._state = (sh, model)
            return Shakkala._state

    def available(self):
        if low_memory():
            return False, LOW_MEMORY_REASON
        import importlib.util
        if os.getenv("ENABLE_SHAKKALA", "0").lower() not in ("1", "true"):
            return False, "disabled (set ENABLE_SHAKKALA=1 and install requirements-optional.txt)"
        if importlib.util.find_spec("shakkala") is None or importlib.util.find_spec("tf_keras") is None:
            return False, "shakkala / tensorflow / tf_keras not installed (requirements-optional.txt)"
        return True, None

    def diacritize(self, text: str) -> EngineOutput:
        t0 = time.time()
        sh, model = self._model()
        plain = strip_diacritics(text)
        with self._lock:
            pred = model.predict(sh.prepare_input(plain), verbose=0)[0]
            res = sh.get_final_text(plain, sh.logits_to_text(pred))
        toks = [TokenResult(source=strip_diacritics(w), diac=w) for w in res.split()]
        return EngineOutput(self.name, res, toks, int((time.time() - t0) * 1000))


# --------------------------------------------------------------------------- registry
def build_registry(include_eval_only: bool = False) -> dict[str, Engine]:
    """Runtime engines. CAMeL's GLF/LEV BERT models are evaluation-only: they return morphology
    but no diacritics, so loading them at runtime would only cost memory."""
    engines: list[Engine] = [CamelBert("msa"), CamelMLE("msa"), Mishkal(), CamelBert("egy"), CamelMLE("egy"), Shakkala()]
    if include_eval_only:
        engines += [CamelBert("glf"), CamelBert("lev")]
    return {e.name: e for e in engines}


REGISTRY = build_registry()

# Engine to use per variety (see docs/DIACRITIZATION_EVALUATION.md). Other varieties: no diacritizer.
PRIMARY_BY_VARIETY = {"msa": "camel-bert-msa", "egy": "camel-bert-egy"}
SECONDARY = "mishkal"

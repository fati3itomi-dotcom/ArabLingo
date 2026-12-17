"""Context-aware diacritization pipeline.

    text ──► dialect / variety ──► primary engine (CAMeL BERT for that variety)
                                   + secondary engine (Mishkal, MSA only)
                                   + morphological analyzer (all readings of each word)
         ──► per-token evidence: candidates, status (confident / ambiguous / engines_disagree / unknown_word)
         ──► AI provider picks a reading for ambiguous tokens using sentence meaning
             (choices are validated: must be one of the candidates, or exactly the same letters)
         ──► fully vocalized text + per-token alternatives for the UI

Why this design (see docs/DIACRITIZATION_EVALUATION.md): on our test set every homograph
error made by CAMeL BERT happened where two different lemmas tied for the top score, and the
correct reading was always among the candidates. So the engines generate and rank readings;
the AI chooses between them by meaning; the user / expert can always see and change the choice.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .analyzer import MorphAnalyzer
from .arabic import FATHA, SHADDA, SUKUN, SUN_LETTERS, has_arabic, normalize_for_compare, split_letters, strip_diacritics
from .engines import PRIMARY_BY_VARIETY, REGISTRY, SECONDARY, TokenResult, low_memory

DIACRITIZED_VARIETIES = {"msa", "egy"}          # varieties with a real diacritizing model
_TOKEN_RE = re.compile(r"[ء-يًٰ-ْـ]+|[A-Za-z0-9]+|\S")


@dataclass
class Candidate:
    id: str
    diac: str
    lemma: str | None = None
    pos: str | None = None
    gloss: str | None = None
    score: float | None = None
    sources: list[str] = field(default_factory=list)


@dataclass
class Token:
    index: int
    word: str
    vocalized: str
    status: str = "confident"           # confident | ambiguous | engines_disagree | unknown_word | not_arabic | no_model
    source: str = "engine"              # engine | ai | ai_unverified | user | none
    confidence: float | None = None
    engine_choice: str | None = None
    secondary_choice: str | None = None
    candidates: list[Candidate] = field(default_factory=list)
    note: str | None = None
    reason: str | None = None


@dataclass
class PipelineResult:
    text: str
    variety: str
    engine: str | None
    secondary: str | None
    tokens: list[Token]
    notes: list[str] = field(default_factory=list)
    ai_applied: bool = False

    @property
    def vocalized(self) -> str | None:
        if self.engine is None:
            return None
        return rebuild(self.text, self.tokens)

    @property
    def ambiguous(self) -> list[int]:
        return [t.index for t in self.tokens if t.status in ("ambiguous", "engines_disagree") and t.source not in ("ai", "user")]

    def as_dict(self) -> dict:
        return {
            "text": self.text, "variety": self.variety, "engine": self.engine, "secondary_engine": self.secondary,
            "vocalized": self.vocalized, "ai_applied": self.ai_applied, "notes": self.notes,
            "ambiguous_tokens": self.ambiguous,
            "tokens": [{**t.__dict__, "candidates": [c.__dict__ for c in t.candidates]} for t in self.tokens],
        }


# ---------------------------------------------------------------------------- helpers
def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def rebuild(text: str, tokens: list[Token]) -> str:
    """Put vocalized tokens back into the original string, keeping spaces and punctuation."""
    out, pos = [], 0
    plain = text
    for t in tokens:
        i = plain.find(t.word, pos)
        if i < 0:
            continue
        out.append(plain[pos:i])
        out.append(t.vocalized)
        pos = i + len(t.word)
    out.append(plain[pos:])
    return "".join(out)


def core(diac: str) -> tuple:
    """Normalized letters + marks without the last letter's marks (case ending), so that spelling
    conventions (article lam, sun-letter shadda, helper vowels) do not count as different readings."""
    L = normalize_for_compare(diac)
    return tuple(L[:-1]) + ((L[-1][0], ""),) if L else ()


_PROCLITICS = ("", "و", "ف", "ب", "ك", "وب", "فب", "وك", "فك")


def complete_marks(diac: str) -> str:
    """Add predictable marks some engines omit, for learner-friendly full tashkeel:
    sukun on a moon-letter article lam, shadda on the sun letter after the article,
    fatha before a bare long alif."""
    L = [[b, m] for b, m in split_letters(diac)]
    base = "".join(b for b, _ in L)
    for pre in _PROCLITICS:
        i = len(pre)
        if base.startswith(pre + "ال") and len(base) > i + 3:
            alif, lam, nxt = L[i], L[i + 1], L[i + 2]
            alif[1] = ""
            if nxt[0] in SUN_LETTERS:
                lam[1] = ""
                if SHADDA not in nxt[1]:
                    nxt[1] = SHADDA + nxt[1]
            elif not lam[1]:
                lam[1] = SUKUN
            break
    if L and L[0][0] == "ا":          # hamzat al-wasl: not pronounced inside speech, left unmarked
        L[0][1] = ""
    for k in range(len(L) - 1):
        b, m = L[k]
        nb, nm = L[k + 1]
        if nb == "ا" and not nm and k > 0 and has_arabic(b) and not any(c in m for c in "ًٌٍَُِْ"):
            L[k][1] = m + FATHA
    return unicodedata.normalize("NFC", "".join(b + m for b, m in L))


# ---------------------------------------------------------------------------- pipeline
class DiacritizationPipeline:
    def __init__(self):
        self.analyzers: dict[str, MorphAnalyzer] = {}

    def analyzer(self, variety: str) -> MorphAnalyzer:
        v = variety if variety in ("msa", "egy", "glf", "lev") else "msa"
        if v not in self.analyzers:
            self.analyzers[v] = MorphAnalyzer(v)
        return self.analyzers[v]

    def status(self) -> dict:
        out = {}
        for name, e in REGISTRY.items():
            ok, why = e.available()
            out[name] = {"label": e.label, "variety": e.variety, "available": ok, "reason": why, "kind": e.kind}
        return out

    def run(self, text: str, variety: str = "msa", use_secondary: bool = True) -> PipelineResult:
        text = text.strip()
        words = tokenize(text)
        diac_variety = variety if variety in DIACRITIZED_VARIETIES else None
        low = low_memory()
        if low and diac_variety == "egy":       # the Egyptian diacritizer (CAMeL BERT) is not loaded on this server
            diac_variety = None
        if diac_variety is None:
            toks = [Token(i, w, w, status="no_model" if has_arabic(w) else "not_arabic", source="none")
                    for i, w in enumerate(words)]
            res = PipelineResult(text, variety, None, None, toks)
            if low and variety in DIACRITIZED_VARIETIES:
                res.notes.append("This server runs with LOW_MEMORY=true, so the local diacritizer for this variety is "
                                 "not loaded. Pronunciation comes from the AI (letters checked, marked unverified).")
            else:
                res.notes.append(
                    "No reliable automatic diacritizer exists for this dialect: CAMeL Tools' Gulf and Levantine models "
                    "analyze morphology but return no diacritics, and Mishkal is MSA-only. Pronunciation comes from the "
                    "AI (marked unverified) and the fully vocalized MSA equivalent is produced by the MSA pipeline.")
            for t in toks:
                if t.status == "no_model":
                    t.candidates = self._analyzer_candidates(t, variety)
            return res

        # LOW_MEMORY: Mishkal (~55 MB) is the only local diacritizer; the AI picks among its readings
        primary = REGISTRY["mishkal" if low else PRIMARY_BY_VARIETY[diac_variety]]
        ok, why = primary.available()
        if not ok:
            raise RuntimeError(why)
        p_out = primary.diacritize(strip_diacritics(text))
        s_out = None
        secondary = REGISTRY[SECONDARY] if (use_secondary and diac_variety == "msa" and not low) else None
        if secondary and secondary.available()[0]:
            s_out = secondary.diacritize(strip_diacritics(text))

        p_map = self._align(words, p_out.tokens)
        s_map = self._align(words, s_out.tokens) if s_out else {}
        tokens = []
        for i, w in enumerate(words):
            if not has_arabic(w):
                tokens.append(Token(i, w, w, status="not_arabic", source="none"))
                continue
            pt: TokenResult | None = p_map.get(i)
            st: TokenResult | None = s_map.get(i)
            tok = Token(i, w, w)
            if pt is None or not pt.known:
                tok.status = "unknown_word"
                tok.note = "Not in the morphology database (dialect word, name or typo)."
                tok.source = "none"
                if st and st.diac != strip_diacritics(st.diac):
                    tok.secondary_choice = st.diac
                tok.candidates = self._merge([], st, i, w, diac_variety)
                tokens.append(tok)
                continue
            tok.engine_choice = pt.diac
            tok.vocalized = complete_marks(pt.diac)
            tok.secondary_choice = st.diac if st else None
            tok.candidates = self._merge(pt.alternatives, st, i, w, diac_variety, primary.name if low else "camel")
            # status
            scored = [a for a in pt.alternatives if a.score is not None]
            if scored:
                best = max(a.score for a in scored)
                top_lemmas = {(a.lemma, a.pos) for a in scored if a.score >= best - 1e-6}
                tok.confidence = round(best / (sum(a.score for a in scored[:3]) or 1), 3)
                if len(top_lemmas) > 1:
                    tok.status = "ambiguous"
                    tok.reason = "Several readings with different meanings scored equally; context must decide."
            if low and len({core(c.diac) for c in tok.candidates}) > 1:
                tok.status = "ambiguous"
                tok.reason = ("Mishkal proposes several readings (different words or forms); the context must decide. "
                              "This server runs with LOW_MEMORY=true, without the CAMeL Tools models.")
            if tok.status == "confident" and st and core(st.diac) != core(pt.diac):
                # flag only when Mishkal's reading is a different *word* (another lemma), not a vowel slip
                chosen_lemma = pt.alternatives[0].lemma if pt.alternatives else None
                other = next((c for c in tok.candidates if core(c.diac) == core(st.diac) and c.lemma), None)
                if other and other.lemma != chosen_lemma:
                    tok.status = "engines_disagree"
                    tok.reason = f"CAMeL Tools chose {pt.diac}; Mishkal chose {st.diac}."
            tokens.append(tok)
        return PipelineResult(text, variety, primary.name, secondary.name if s_out else None, tokens)

    # ---------------------------------------------------------------- AI integration
    def evidence(self, res: PipelineResult) -> list[dict]:
        """Token evidence in the AI contract format (schemas.TokenEvidence)."""
        out = []
        for t in res.tokens:
            if t.status == "not_arabic":
                continue
            out.append({"index": t.index, "word": t.word,
                        "status": t.status if t.status in ("confident", "ambiguous", "engines_disagree", "unknown_word") else "unknown_word",
                        "engine_choice": t.engine_choice,
                        "candidates": [{"id": c.id, "diac": c.diac, "lemma": c.lemma, "pos": c.pos, "gloss": c.gloss,
                                        "sources": c.sources} for c in t.candidates[:10]]})
        return out

    def apply_ai(self, res: PipelineResult, choices) -> list[str]:
        """Apply AI choices. Returns validation messages for choices that were rejected."""
        rejected = []
        by_index = {t.index: t for t in res.tokens}
        for ch in choices or []:
            t = by_index.get(ch.index)
            if t is None or t.status == "not_arabic":
                rejected.append(f"token {ch.index}: no such Arabic token")
                continue
            if ch.candidate_id:
                cand = next((c for c in t.candidates if c.id == ch.candidate_id), None)
                if not cand:
                    rejected.append(f"token {ch.index}: unknown candidate {ch.candidate_id}")
                    continue
                t.vocalized = complete_marks(cand.diac)
                t.source = "ai"
            elif ch.diac:
                if strip_diacritics(ch.diac) != strip_diacritics(t.word):
                    rejected.append(f"token {ch.index}: AI vocalization changes the letters — ignored")
                    continue
                t.vocalized = complete_marks(ch.diac)
                t.source = "ai_unverified"
                t.note = "Reading proposed by the AI but not found in the morphology database — needs expert review."
            else:
                continue
            t.confidence = ch.confidence
            t.reason = ch.reason or t.reason
            if ch.confidence < 0.5:
                t.note = (t.note or "") + " Low AI confidence — alternatives shown."
            res.ai_applied = True
        return rejected

    def apply_ai_vocalized_dialect(self, res: PipelineResult, vocalized: str | None):
        """For dialects without a diacritizer: accept an AI-proposed vocalization if letters match."""
        if not vocalized or res.engine is not None:
            return False
        v_words = tokenize(vocalized)
        ar = [t for t in res.tokens if t.status == "no_model"]
        v_ar = [w for w in v_words if has_arabic(w)]
        if len(ar) != len(v_ar):
            return False
        for t, v in zip(ar, v_ar):
            if strip_diacritics(v) != strip_diacritics(t.word):
                return False
        for t, v in zip(ar, v_ar):
            t.vocalized, t.source = v, "ai_unverified"
        res.engine = "ai-proposed"
        res.notes.append("Dialect vocalization proposed by the AI — not verified by a diacritization model.")
        return True

    # ---------------------------------------------------------------- internals
    @staticmethod
    def _align(words: list[str], toks: list[TokenResult]) -> dict[int, TokenResult]:
        out, j = {}, 0
        for i, w in enumerate(words):
            plain = strip_diacritics(w)
            k = j
            while k < len(toks) and strip_diacritics(toks[k].source) != plain and strip_diacritics(toks[k].diac) != plain:
                k += 1
            if k < len(toks):
                out[i] = toks[k]
                j = k + 1
        return out

    def _analyzer_candidates(self, t: Token, variety: str) -> list[Candidate]:
        an = self.analyzer(variety)
        if not an.available()[0]:
            return []
        out = []
        for k, r in enumerate(an.readings(t.word, 8)):
            out.append(Candidate(f"t{t.index}a{k}", r["diac"], r["lemma"], r["pos"], r["gloss"], None, [f"analyzer-{an.variety}"]))
        return out

    def _merge(self, alts, st: TokenResult | None, i: int, w: str, variety: str, src_name: str = "camel") -> list[Candidate]:
        """Candidates: primary engine readings (ranked) + Mishkal choice + analyzer readings, deduplicated."""
        cands: list[Candidate] = []
        seen: dict[tuple, Candidate] = {}

        def add(diac, lemma, pos, gloss, score, src):
            key = (core(diac), lemma)
            if key in seen:
                if src not in seen[key].sources:
                    seen[key].sources.append(src)
                return
            c = Candidate(f"t{i}c{len(cands)}", diac, lemma, pos, gloss, score, [src])
            seen[key] = c
            cands.append(c)

        for a in alts:
            add(a.diac, a.lemma, a.pos, a.gloss, a.score, src_name)
        if st and st.diac != strip_diacritics(st.diac):
            match = next((c for c in cands if core(c.diac) == core(st.diac)), None)
            if match:
                match.sources.append("mishkal")
            else:
                add(st.diac, None, None, None, None, "mishkal")
        an = self.analyzer(variety)
        if an.available()[0]:
            for r in an.readings(w, 10):
                if not any(c.lemma == r["lemma"] and c.pos == r["pos"] for c in cands):
                    add(r["diac"], r["lemma"], r["pos"], r["gloss"], None, "analyzer")
        return cands[:14]


PIPELINE = DiacritizationPipeline()

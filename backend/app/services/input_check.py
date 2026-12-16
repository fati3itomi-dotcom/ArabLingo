"""Input error detection and correction suggestions (runs BEFORE translation).

Two stages, both server-side:

1. Local checker (deterministic, no network):
   * every Arabic word is looked up in the CAMeL Tools morphology databases for MSA, Egyptian,
     Gulf and Levantine Arabic, plus ArabLingo's dialect-marker list and its dictionary;
     colloquial forms (letter elongation حلوووو, attached ل+pronoun يبغالها, negation ما...ش) are accepted;
   * a word found nowhere is "suspicious"; one-edit corrections are generated (missing / extra /
     substituted / swapped letter, missing or extra space) and kept only if they are real words;
   * each edit is weighted by how likely it is for the input method: neighbouring keys for typing,
     letters that differ only by dots for OCR and handwriting, similar sounds for speech;
   * Latin text typed with the wrong keyboard layout (hgsghl ugd;l -> السلام عليكم) is detected.
2. AI review (optional, see INPUT_CHECK_AI): the provider sees the sentence, the suspicious words
   and the candidates, and can confirm a correction, propose another one (validated: at most two
   letters changed, must not touch dialect markers), flag a real-word error in context, or declare
   a suspicious word valid (dialect, name, rare word) — which removes the local suggestion.

Nothing is ever applied automatically: the API returns suggestions; the user accepts or keeps the original.
Suggestions below the confidence threshold are dropped, so valid or uncertain input is not interrupted.
"""
from __future__ import annotations

import logging
import math
import re
import unicodedata
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.base import IntegrationMissing, ProviderError
from ..ai.registry import get_provider
from ..ai.schemas import (DialectEvidence, InputCandidate, InputCheckRequest, InputToken, SuspiciousToken)
from ..config import get_settings
from ..db.models import DictionaryEntry, InputCheck
from ..diacritization.arabic import strip_diacritics
from ..diacritization.pipeline import PIPELINE
from .dialect_id import _MARKER_INDEX, DialectService, _norm_word, dialect_markers

log = logging.getLogger(__name__)

LETTERS = "ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىي"
_WORD_RE = re.compile(r"[ء-غف-يً-ْٰـ]+")
_DIAC_RE = re.compile(r"[ً-ْٰـ]")
_CLITIC_FRAGMENTS = {"ال", "لل", "وال", "بال", "كال", "فال", "وب", "ول", "وك", "فب", "فل"}

# ---------------------------------------------------------------------- keyboard (Arabic 101 layout)
LATIN_TO_AR = {
    "q": "ض", "w": "ص", "e": "ث", "r": "ق", "t": "ف", "y": "غ", "u": "ع", "i": "ه", "o": "خ", "p": "ح", "[": "ج", "]": "د",
    "a": "ش", "s": "س", "d": "ي", "f": "ب", "g": "ل", "h": "ا", "j": "ت", "k": "ن", "l": "م", ";": "ك", "'": "ط",
    "z": "ئ", "x": "ء", "c": "ؤ", "v": "ر", "b": "لا", "n": "ى", "m": "ة", ",": "و", ".": "ز", "/": "ظ", "`": "ذ",
    "H": "أ", "Y": "إ", "N": "آ", "B": "لآ", "T": "لإ", "G": "لأ",
}
AR_TO_LATIN = {v: k for k, v in LATIN_TO_AR.items() if len(v) == 1 and k.islower() or k in "[];',./`"}
_ROWS = [("ضصثقفغعهخحجد", 0.0), ("شسيبلاتنمكط", 0.25), ("ئءؤر\x00ىةوزظ", 0.75)]
_POS = {ch: (x + off, y) for y, (row, off) in enumerate(_ROWS) for x, ch in enumerate(row) if ch != "\x00"}


def keyboard_adjacent(a: str, b: str) -> bool:
    pa, pb = _POS.get(a), _POS.get(b)
    return bool(pa and pb) and math.dist(pa, pb) <= 1.3


# Letters that differ only by dots / small strokes (OCR and handwriting confusions)
OCR_GROUPS = ["بتثنيئ", "جحخ", "دذ", "رز", "سش", "صض", "طظ", "عغ", "فق", "هة", "ىي", "وؤ", "اأإآ", "ءئؤ"]
# Letters that sound alike / are commonly confused in spelling and speech recognition
PHONETIC_GROUPS = ["سصث", "تط", "دض", "ذزظ", "ضظ", "هةح", "اأإآى", "قك", "ءأؤئ"]


def _same_group(a: str, b: str, groups) -> bool:
    return any(a in g and b in g for g in groups)


# Weight of each edit kind per input method (higher = more plausible)
PRIORS = {
    "text":        {"keyboard": 1.0, "phonetic": 0.8, "ocr": 0.5, "other": 0.04, "extra": 0.6, "double": 1.0,
                    "missing": 0.6, "swap": 0.9, "split": 0.6, "join": 0.6},
    "voice":       {"keyboard": 0.1, "phonetic": 1.0, "ocr": 0.2, "other": 0.05, "extra": 0.4, "double": 0.4,
                    "missing": 0.5, "swap": 0.1, "split": 0.8, "join": 0.8},
    "image":       {"keyboard": 0.15, "phonetic": 0.3, "ocr": 1.0, "other": 0.1, "extra": 0.6, "double": 0.6,
                    "missing": 0.6, "swap": 0.1, "split": 0.9, "join": 0.9},
    "handwriting": {"keyboard": 0.1, "phonetic": 0.3, "ocr": 1.0, "other": 0.15, "extra": 0.5, "double": 0.5,
                    "missing": 0.5, "swap": 0.1, "split": 0.5, "join": 0.5},
}
ERROR_TYPE = {"keyboard": "keyboard_typo", "phonetic": "substituted_letter", "ocr": "substituted_letter",
              "other": "substituted_letter", "extra": "extra_letter", "double": "extra_letter",
              "missing": "missing_letter", "swap": "swapped_letters", "split": "missing_space", "join": "extra_space"}


def edit_distance(a: str, b: str) -> int:
    """Damerau-Levenshtein (optimal string alignment)."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            c = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def plain(w: str) -> str:
    return unicodedata.normalize("NFC", _DIAC_RE.sub("", w))


# ---------------------------------------------------------------------- data classes
@dataclass
class Tok:
    index: int
    start: int
    end: int
    word: str                       # as typed (may contain diacritics)
    plain: str
    status: str = "known"           # known | dialect_valid | unknown | skipped
    why: str | None = None
    known_in: list[str] = field(default_factory=list)


@dataclass
class Cand:
    text: str
    kind: str
    lp: float
    known_in: list[str]
    span: int = 1
    weight: float = 0.0


# ---------------------------------------------------------------------- local checker
class LocalChecker:
    VARIETIES = ("msa", "egy", "glf", "lev")

    def __init__(self):
        self._avail: dict[str, bool] = {}

    def databases(self) -> list[str]:
        out = []
        for v in self.VARIETIES:
            if v not in self._avail:
                self._avail[v] = PIPELINE.analyzer(v).available()[0]
            if self._avail[v]:
                out.append(v)
        return out

    def known(self, w: str) -> dict[str, float]:
        out = {}
        for v in self.databases():
            lp = PIPELINE.analyzer(v).lookup(w)
            if lp is not None:
                out[v] = lp
        return out

    def validity(self, w: str, extra_words: set[str]) -> tuple[bool, str | None, list[str]]:
        """Is this (undiacritized) word acceptable as written? Returns (valid, reason, databases)."""
        if len(w) <= 1:
            return True, "short", []
        k = self.known(w)
        if k:
            return True, "morphology", sorted(k)
        n = _norm_word(w)
        if n in _MARKER_INDEX:
            return True, "dialect_marker", []
        if n in extra_words or w in extra_words:
            return True, "dictionary", []
        collapsed = re.sub(r"(.)\1{2,}", r"\1", w)            # حلوووو -> حلو (expressive elongation)
        if collapsed != w and (self.known(collapsed) or len(collapsed) >= 2 and self.known(re.sub(r"(.)\1{2,}", r"\1\1", w))):
            return True, "elongation", []
        m = re.match(r"^(.{2,}?)(ل(?:ي|ك|ه|ها|هم|هن|كم|نا))$", w)   # يبغالها، قلتلك: colloquial attached preposition
        if m:
            stem = m.group(1)
            variants = {stem}
            if stem.endswith("ا"):
                variants |= {stem[:-1] + "ى", stem[:-1] + "ي"}
            if any(self.known(v) or _norm_word(v) in _MARKER_INDEX for v in variants):
                return True, "colloquial_suffix", []
        m = re.match(r"^ما?(.{2,})ش$", w)                     # ماتقلقش، مبيعرفش: dialect negation
        if m and self.known(m.group(1)):
            return True, "dialect_negation", []
        return False, None, []

    # ------------------------------------------------------------------ candidates
    @staticmethod
    def _sub_kind(a: str, b: str, method: str) -> str:
        """The most plausible explanation of typing b instead of a, for this input method."""
        kinds = []
        if keyboard_adjacent(a, b):
            kinds.append("keyboard")
        if _same_group(a, b, OCR_GROUPS):
            kinds.append("ocr")
        if _same_group(a, b, PHONETIC_GROUPS):
            kinds.append("phonetic")
        pri = PRIORS.get(method, PRIORS["text"])
        return max(kinds, key=lambda k: pri[k]) if kinds else "other"

    def _edits(self, w: str, method: str = "text"):
        n = len(w)
        for i in range(n):                                   # extra letter typed
            kind = "double" if (i > 0 and w[i] == w[i - 1]) or (i + 1 < n and w[i] == w[i + 1]) else "extra"
            yield w[:i] + w[i + 1:], kind
        for i in range(n - 1):                               # swapped neighbours
            if w[i] != w[i + 1]:
                yield w[:i] + w[i + 1] + w[i] + w[i + 2:], "swap"
        for i in range(n):                                   # substituted letter
            for c in LETTERS:
                if c != w[i]:
                    yield w[:i] + c + w[i + 1:], self._sub_kind(w[i], c, method)
        for i in range(n + 1):                               # missing letter
            for c in LETTERS:
                yield w[:i] + c + w[i:], "missing"

    def candidates(self, w: str, method: str, extra_words: set[str], ocr_only: bool = False) -> list[Cand]:
        pri = PRIORS.get(method, PRIORS["text"])
        best: dict[str, Cand] = {}
        for cand, kind in self._edits(w, method):
            if len(cand) < 2 or cand == w:
                continue
            if ocr_only and kind not in ("ocr",):
                continue
            k = self.known(cand)
            if not k:
                continue
            lp = max(k.values())
            weight = pri[kind] * 10 ** (lp / 2)
            if cand not in best or weight > best[cand].weight:
                best[cand] = Cand(cand, kind, lp, sorted(k), 1, weight)
        if len(w) >= 5 and not ocr_only:                     # missing space: ذهبتالى -> ذهبت الى
            for i in range(2, len(w) - 1):
                a, b = w[:i], w[i:]
                if a in _CLITIC_FRAGMENTS or b in _CLITIC_FRAGMENTS or len(b) < 2:
                    continue
                ka, kb = self.known(a), self.known(b)
                if ka and kb:
                    la, lb = max(ka.values()), max(kb.values())
                    lp = (la + lb) / 2 - 0.5 - max(0.0, -4.5 - min(la, lb))   # two words: penalty, more if one is rare
                    weight = pri["split"] * 10 ** (lp / 2)
                    text = f"{a} {b}"
                    if text not in best or weight > best[text].weight:
                        best[text] = Cand(text, "split", lp, sorted(set(ka) & set(kb)) or sorted(ka), 1, weight)
        return sorted(best.values(), key=lambda c: -c.weight)

    # ------------------------------------------------------------------ keyboard layout
    def layout_check(self, text: str, source_language: str) -> dict | None:
        """Latin letters typed while meaning Arabic (Arabic keyboard layout was not switched on), or the reverse."""
        words = text.split()
        if not words:
            return None
        latin = [w for w in words if re.fullmatch(r"[A-Za-z\[\];',./`]+", w)]
        if source_language in ("ar", "auto") and latin and len(latin) == len(words):
            mapped = ["".join(LATIN_TO_AR.get(ch, LATIN_TO_AR.get(ch.lower(), ch)) for ch in w) for w in words]
            scored = [(m, self.known(m)) for m in mapped if len(m) >= 2]
            if not scored:
                return None
            ok = [m for m, k in scored if k]
            ratio = len(ok) / len(scored)
            if ratio >= 0.6 and any(len(m) >= 3 for m in ok):
                return {"suggestion": " ".join(mapped), "confidence": round(min(0.97, 0.6 + 0.37 * ratio), 3),
                        "reason_en": "This looks like Arabic typed while the keyboard was set to English.",
                        "reason_ar": "يبدو أن النص كُتب بلوحة المفاتيح الإنجليزية بدل العربية."}
        if source_language not in ("ar", "auto") and all(_WORD_RE.fullmatch(w) for w in words):
            mapped = ["".join(AR_TO_LATIN.get(ch, "") for ch in plain(w)) for w in words]
            if all(len(m) >= 2 and re.search(r"[aeiouy]", m) for m in mapped) and not any(self.known(plain(w)) for w in words):
                return {"suggestion": " ".join(mapped), "confidence": 0.75,
                        "reason_en": "This looks like Latin text typed while the keyboard was set to Arabic.",
                        "reason_ar": "يبدو أن النص كُتب بلوحة المفاتيح العربية بدل الإنجليزية."}
        return None

    # ------------------------------------------------------------------ main
    def analyze(self, text: str, method: str, *, variety: str | None, dialectal: bool, extra_words: set[str],
                low_ocr_words: set[str]) -> dict:
        tokens = [Tok(i, m.start(), m.end(), m.group(), plain(m.group())) for i, m in enumerate(_WORD_RE.finditer(text))]
        dbs = self.databases()
        out = {"tokens": tokens, "suspicious": [], "analyzer": bool(dbs), "databases": dbs}
        if not dbs:
            for t in tokens:
                t.status, t.why = "skipped", "no_morphology_db"
            return out
        for t in tokens:
            ok, why, kin = self.validity(t.plain, extra_words)
            t.why, t.known_in = why, kin
            t.status = "known" if ok and why in ("morphology", "short") else ("dialect_valid" if ok else "unknown")
        base = 0.92
        if dialectal or (variety and variety != "msa"):
            base = 0.86                                     # dialect text: be more careful
        if method in ("image", "handwriting"):
            base = 0.94
        for t in tokens:
            low_ocr = t.plain in low_ocr_words
            if t.status == "dialect_valid":
                continue
            if t.status == "known" and not low_ocr:
                continue
            reasons = ["unknown_word"] if t.status == "unknown" else []
            if low_ocr:
                reasons.append("ocr_low_confidence")
            cands = self.candidates(t.plain, method, extra_words, ocr_only=(t.status == "known"))
            # extra space: this word + the next one form a known word (المدر سة -> المدرسة)
            nxt = tokens[t.index + 1] if t.index + 1 < len(tokens) else None
            if t.status == "unknown" and nxt and not text[t.end:nxt.start].strip():
                joined = t.plain + nxt.plain
                k = self.known(joined)
                if k and nxt.status != "known" or k and len(t.plain) <= 3:
                    lp = max(k.values())
                    pri = PRIORS.get(method, PRIORS["text"])["join"]
                    cands.append(Cand(joined, "join", lp, sorted(k), 2, pri * 10 ** (lp / 2)))
                    cands.sort(key=lambda c: -c.weight)
            total = sum(c.weight for c in cands)
            conf = None
            if cands:
                share = cands[0].weight / total
                short = 0.85 if len(t.plain) <= 3 else 1.0
                b = base if t.status == "unknown" else 0.6   # a real word flagged only by OCR confidence
                conf = round(b * share * short, 3)
            out["suspicious"].append({"tok": t, "reasons": reasons, "cands": cands[:6], "conf": conf,
                                      "shares": [round(c.weight / total, 3) for c in cands[:6]] if total else []})
        return out


LOCAL = LocalChecker()
DIALECT = DialectService()


# ---------------------------------------------------------------------- orchestration
def _replace(text: str, edits: list[tuple[int, int, str]]) -> str:
    out = text
    for s, e, new in sorted(edits, key=lambda x: -x[0]):
        out = out[:s] + new + out[e:]
    return out


def _reason(kind: str, method: str, ui: str) -> str:
    ar = {"keyboard_typo": "حرف قريب على لوحة المفاتيح.", "missing_letter": "يبدو أن حرفًا ناقص.",
          "extra_letter": "يبدو أن هناك حرفًا زائدًا.", "swapped_letters": "حرفان متجاوران مقلوبان.",
          "substituted_letter": "حرف مكان حرف آخر.", "ocr_error": "خطأ محتمل في قراءة الصورة (تشابه النقاط).",
          "missing_space": "يبدو أن مسافة سقطت بين كلمتين.", "extra_space": "يبدو أن الكلمة انقسمت بمسافة زائدة."}
    en = {"keyboard_typo": "A neighbouring key was probably pressed.", "missing_letter": "A letter seems to be missing.",
          "extra_letter": "There seems to be an extra letter.", "swapped_letters": "Two neighbouring letters seem swapped.",
          "substituted_letter": "One letter seems to be replaced by another.",
          "ocr_error": "Possible image-reading error (letters that differ only by dots).",
          "missing_space": "A space between two words seems to be missing.",
          "extra_space": "One word seems to be split by an extra space."}
    return (ar if ui == "ar" else en).get(kind, "")


def _error_type(kind: str, method: str) -> str:
    et = ERROR_TYPE.get(kind, "typo")
    if method in ("image", "handwriting") and kind in ("ocr", "other", "phonetic", "keyboard"):
        return "ocr_error"
    return et


def _dictionary_words(db: Session) -> set[str]:
    try:
        rows = db.execute(select(DictionaryEntry.normalized)).scalars().all()
    except Exception:
        return set()
    out = set()
    for r in rows:
        for w in (r or "").split():
            out.add(_norm_word(w))
    return out


def check_input(db: Session, body) -> dict:
    s = get_settings()
    text = body.text
    method = body.input_method
    ui = body.ui_language
    provider = get_provider()
    resp = {"id": None, "status": "ok", "original_text": text, "suggested_text": None, "suggestions": [],
            "input_method": method, "thresholds": {"min_confidence": s.input_check_min_confidence,
                                                    "realword_min_confidence": s.input_check_realword_min_confidence},
            "ai": {"status": "not_used", "provider": provider.name}, "local": {}}
    if not s.input_check_enabled:
        resp["status"] = "disabled"
        return resp

    # 1) wrong keyboard layout (whole input)
    lay = LOCAL.layout_check(text, body.source_language)
    if lay and lay["confidence"] >= s.input_check_min_confidence:
        sug = {"index": 0, "span": 0, "start": 0, "end": len(text), "original": text, "suggestion": lay["suggestion"],
               "error_type": "keyboard_layout", "confidence": lay["confidence"], "source": "local", "verified": True,
               "reason": lay["reason_ar" if ui == "ar" else "reason_en"], "alternatives": []}
        return _finish(db, resp, text, [sug], body)

    # 2) dialect context
    det = None
    markers = dialect_markers(text)
    variety = body.source_dialect if body.source_dialect not in ("auto", "", None) else None
    if variety is None and DIALECT.available()[0] and _WORD_RE.search(text):
        try:
            det = DIALECT.identify(text)
            variety = det["variety"]
        except Exception:                                 # noqa: BLE001 — dialect ID is optional here
            det = None
    dialectal = bool(markers) or (variety not in (None, "msa"))
    low_ocr = {plain(w.get("text", "")) for w in (body.ocr_words or []) if (w.get("confidence") is not None and w["confidence"] < 0.6)}
    local = LOCAL.analyze(text, method, variety=variety, dialectal=dialectal, extra_words=_dictionary_words(db),
                          low_ocr_words=low_ocr)
    tokens: list[Tok] = local["tokens"]
    resp["local"] = {"analyzer_available": local["analyzer"], "databases": local["databases"],
                     "words": len(tokens), "suspicious": len(local["suspicious"]),
                     "variety": variety, "dialect_markers": [m["word"] for m in markers]}

    # candidate ids for the AI
    cid: dict[str, tuple] = {}
    susp_req = []
    for sp in local["suspicious"]:
        t = sp["tok"]
        cl = []
        for k, (c, share) in enumerate(zip(sp["cands"], sp["shares"])):
            i = f"t{t.index}k{k}"
            cid[i] = (t, c)
            cl.append(InputCandidate(id=i, text=c.text, error_type=_error_type(c.kind, method), known_in=c.known_in,
                                     local_score=share))
        susp_req.append(SuspiciousToken(index=t.index, word=t.word, reasons=sp["reasons"], candidates=cl,
                                        local_confidence=sp["conf"]))

    # 3) AI review
    mode = s.input_check_ai
    call_ai = provider.mode != "none" and tokens and (
        mode == "always" or (mode == "suspicious" and (susp_req or method in ("image", "handwriting") or not local["analyzer"])))
    ai_out = None
    if call_ai:
        d_ev = None
        if det:
            d_ev = DialectEvidence(variety=det["variety"], variety_score=det["variety_score"],
                                   low_confidence=det["low_confidence"], top=det["top"][:5])
        elif variety:
            d_ev = DialectEvidence(variety=variety, variety_score=1.0, low_confidence=False, user_override=variety)
        req = InputCheckRequest(text=text, input_method=method, source_language=body.source_language,
                                source_dialect=body.source_dialect, ui_language=ui,
                                tokens=[InputToken(index=t.index, word=t.word) for t in tokens],
                                suspicious=susp_req, dialect=d_ev, ocr_confidence=body.ocr_confidence)
        try:
            ai_out = provider.check_input(req, timeout=s.input_check_ai_timeout_seconds)
            resp["ai"] = {"status": "ok", "provider": provider.name}
        except IntegrationMissing as exc:
            resp["ai"] = {"status": "missing_integration", "provider": provider.name, "message": exc.message}
        except ProviderError as exc:
            log.warning("input check: AI provider error: %s", exc)
            resp["ai"] = {"status": "error", "provider": provider.name, "message": str(exc)}
    elif provider.mode == "none":
        resp["ai"] = {"status": "missing_integration", "provider": provider.name,
                      "message": "No AI model is connected; only the local checker was used."}

    suggestions = merge(local, ai_out, tokens, cid, method, ui, s, resp["ai"])
    return _finish(db, resp, text, suggestions, body)


def merge(local: dict, ai_out, tokens: list[Tok], cid: dict, method: str, ui: str, s, ai_info: dict) -> list[dict]:
    by_index = {t.index: t for t in tokens}
    susp = {sp["tok"].index: sp for sp in local["suspicious"]}
    rejected = []
    ai_sug: dict[int, dict] = {}
    ai_valid: dict[int, dict] = {}
    if ai_out is not None:
        for v in ai_out.valid_tokens:
            if v.index in by_index:
                ai_valid[v.index] = v.model_dump()
        for a in ai_out.suggestions:
            ok, why, item = _validate_ai(a, by_index, cid, local, s)
            if ok:
                ai_sug[a.index] = item
            else:
                rejected.append(f"token {a.index}: {why}")
    if rejected:
        ai_info["rejected"] = rejected
    if ai_valid:
        ai_info["valid_tokens"] = list(ai_valid.values())

    out = []
    covered: set[int] = set()
    for idx in sorted(set(susp) | set(ai_sug)):
        if idx in covered:
            continue
        t = by_index[idx]
        sp = susp.get(idx)
        top = sp["cands"][0] if sp and sp["cands"] else None
        local_conf = sp["conf"] if sp else None
        alts = [c.text for c in (sp["cands"][1:4] if sp else [])]
        a = ai_sug.get(idx)
        sug = None
        if idx in ai_valid and not a:
            continue                                        # AI: valid dialect / name / rare word -> no suggestion
        if a:
            if top and a["suggestion"] == top.text and a["span"] == top.span:
                conf = 1 - (1 - a["confidence"]) * (1 - (local_conf or 0))
                src = "local+ai"
            else:
                conf = a["confidence"] if a["verified"] else a["confidence"] * 0.9
                src = "ai"
                if top and top.text != a["suggestion"]:
                    alts = [top.text] + [x for x in alts if x != a["suggestion"]]
            sug = {"span": a["span"], "suggestion": a["suggestion"], "error_type": a["error_type"],
                   "confidence": round(min(conf, 0.99), 3), "source": src, "verified": a["verified"],
                   "reason": a["reason"] or _reason(a["error_type"], method, ui), "realword": a["realword"]}
        elif top and local_conf is not None:
            conf = local_conf * (0.85 if ai_out is not None else 1.0)   # AI saw it and did not confirm
            et = _error_type(top.kind, method)
            sug = {"span": top.span, "suggestion": top.text, "error_type": et, "confidence": round(conf, 3),
                   "source": "local", "verified": True, "reason": _reason(et, method, ui), "realword": False}
        if not sug:
            continue
        need = s.input_check_realword_min_confidence if sug.pop("realword") else s.input_check_min_confidence
        if sug["confidence"] < need:
            continue
        end_tok = by_index.get(idx + sug["span"] - 1, t)
        sug.update(index=idx, start=t.start, end=end_tok.end,
                   original=" ".join(by_index[i].word for i in range(idx, idx + sug["span"]) if i in by_index),
                   alternatives=[x for x in alts if x != sug["suggestion"]][:3])
        covered.update(range(idx, idx + sug["span"]))
        out.append(sug)
    return out


def _validate_ai(a, by_index: dict, cid: dict, local: dict, s) -> tuple[bool, str, dict | None]:
    t = by_index.get(a.index)
    if t is None:
        return False, "no such token", None
    span_toks = [by_index.get(i) for i in range(a.index, a.index + a.span)]
    if any(x is None for x in span_toks):
        return False, "span outside the input", None
    original = " ".join(x.plain for x in span_toks)
    if plain(a.original).strip() != original:
        return False, "original does not match the input", None
    suggestion = a.suggestion
    if a.candidate_id:
        c = cid.get(a.candidate_id)
        if not c or c[0].index != a.index:
            return False, f"unknown candidate {a.candidate_id}", None
        suggestion = c[1].text
    suggestion = plain(suggestion).strip()
    if not suggestion or not _WORD_RE.fullmatch(suggestion.replace(" ", "")):
        return False, "suggestion is not Arabic text", None
    if suggestion == original:
        return False, "suggestion equals the input", None
    if any(_norm_word(x.plain) in _MARKER_INDEX for x in span_toks):
        return False, "refused to change a dialect word", None
    a_n, s_n = original.replace(" ", ""), suggestion.replace(" ", "")
    limit = 1 if len(a_n) <= 4 else 2
    if edit_distance(a_n, s_n) > limit or abs(suggestion.count(" ") - original.count(" ")) > 1:
        return False, "suggestion changes too much (not a typing/OCR error)", None
    if local["analyzer"]:
        verified = all(LOCAL.known(w) or _norm_word(w) in _MARKER_INDEX for w in suggestion.split())
        if not verified and a.confidence < 0.9:
            return False, "suggestion is not a known word and confidence < 0.9", None
        realword = all(x.status in ("known", "dialect_valid") for x in span_toks)
    else:                       # no morphology data: nothing can be verified locally -> strictest threshold
        verified, realword = False, True
    return True, "", {"suggestion": suggestion, "span": a.span, "confidence": a.confidence, "verified": verified,
                      "error_type": a.error_type, "reason": a.reason, "realword": realword}


def _finish(db: Session, resp: dict, text: str, suggestions: list[dict], body) -> dict:
    resp["suggestions"] = suggestions
    if suggestions:
        resp["suggested_text"] = _replace(text, [(x["start"], x["end"], x["suggestion"]) for x in suggestions])
        resp["status"] = "suggestions"
        row = InputCheck(original_text=text, input_method=body.input_method, suggested_text=resp["suggested_text"],
                         suggestions=suggestions, ai_status=resp["ai"]["status"], source_language=body.source_language,
                         source_dialect=body.source_dialect)
        db.add(row)
        db.commit()
        resp["id"] = row.id
    elif resp.get("local", {}).get("suspicious"):
        resp["status"] = "uncertain"                       # something looked odd, but not enough to interrupt
    return resp


def apply_decision(db: Session, check_id: str, decision: str, accepted: list[int] | None, final_text: str | None,
                   replacements: dict[int, str] | None = None) -> dict:
    """Record the user's choice. `replacements` may pick one of a suggestion's listed alternatives."""
    row = db.get(InputCheck, check_id)
    if not row:
        return {}
    sugs = row.suggestions or []
    if decision == "dismiss":
        row.decision = "dismissed"
        db.commit()
        return {"id": row.id, "decision": row.decision, "original_text": row.original_text, "final_text": None,
                "accepted_indices": []}
    if decision == "keep_original":
        chosen = []
    else:
        chosen = [x for x in sugs if accepted is None or x["index"] in accepted]
    repl = {}
    for x in chosen:
        r = (replacements or {}).get(x["index"])
        if r is not None and r not in [x["suggestion"], *x.get("alternatives", [])]:
            raise ValueError(f"replacement for token {x['index']} is not one of the offered suggestions")
        repl[x["index"]] = r or x["suggestion"]
    expected = _replace(row.original_text, [(x["start"], x["end"], repl[x["index"]]) for x in chosen])
    row.decision = ("kept_original" if not chosen else "accepted" if len(chosen) == len(sugs) else "partially_accepted")
    row.accepted_indices = [x["index"] for x in chosen]
    if any(repl[i] != x["suggestion"] for x in chosen for i in [x["index"]]):
        row.suggestions = [{**x, "chosen": repl.get(x["index"])} for x in sugs]
    row.final_text = expected
    row.user_edited = bool(final_text and final_text.strip() != expected.strip())
    if row.user_edited:
        row.final_text = final_text.strip()
    db.commit()
    return {"id": row.id, "decision": row.decision, "original_text": row.original_text, "final_text": row.final_text,
            "accepted_indices": row.accepted_indices}


def link_translation(db: Session, check_id: str | None, text: str, result_id: str) -> dict | None:
    if not check_id:
        return None
    row = db.get(InputCheck, check_id)
    if not row:
        return None
    if row.decision in (None, "pending", "dismissed"):   # translated without an explicit decision
        row.decision = "kept_original" if text.strip() == row.original_text.strip() else "user_edited"
        row.final_text = text
    row.result_id = result_id
    db.commit()
    applied = [x for x in (row.suggestions or []) if x["index"] in (row.accepted_indices or [])]
    return {"id": row.id, "decision": row.decision, "original_text": row.original_text,
            "suggested_text": row.suggested_text, "final_text": row.final_text,
            "applied": [{"original": x["original"], "suggestion": x.get("chosen") or x["suggestion"],
                         "error_type": x["error_type"], "source": x.get("source")} for x in applied],
            "input_method": row.input_method}

"""Small Arabic text helpers shared by the diacritization engines and the evaluation."""
from __future__ import annotations

import re
import unicodedata

FATHATAN, DAMMATAN, KASRATAN = "ً", "ٌ", "ٍ"
FATHA, DAMMA, KASRA, SHADDA, SUKUN = "َ", "ُ", "ِ", "ّ", "ْ"
DAGGER_ALEF = "ٰ"
TATWEEL = "ـ"
HARAKAT = FATHATAN + DAMMATAN + KASRATAN + FATHA + DAMMA + KASRA + SHADDA + SUKUN
ALL_MARKS = HARAKAT + DAGGER_ALEF
_MARKS_RE = re.compile(f"[{ALL_MARKS}{TATWEEL}]")
_ARABIC_LETTER_RE = re.compile(r"[ء-ي]")
SUN_LETTERS = set("تثدذرزسشصضطظلن")


def strip_diacritics(text: str) -> str:
    return _MARKS_RE.sub("", text)


def has_arabic(text: str) -> bool:
    return bool(_ARABIC_LETTER_RE.search(text))


def is_diacritic(ch: str) -> bool:
    return ch in ALL_MARKS


def split_letters(word: str) -> list[tuple[str, str]]:
    """Return [(base_letter, marks)] for a (possibly) diacritized word. Marks are sorted
    so that e.g. shadda+fatha and fatha+shadda compare equal."""
    word = unicodedata.normalize("NFC", word).replace(TATWEEL, "")
    out: list[list[str]] = []
    for ch in word:
        if is_diacritic(ch):
            if out:
                out[-1][1] += ch
        else:
            out.append([ch, ""])
    return [(b, "".join(sorted(m))) for b, m in out]


def diacritic_coverage(text: str) -> float:
    """Share of Arabic letters that carry at least one mark (0..1)."""
    letters = [(b, m) for w in text.split() for b, m in split_letters(w) if _ARABIC_LETTER_RE.match(b)]
    if not letters:
        return 0.0
    return sum(1 for _, m in letters if m) / len(letters)


def normalize_for_compare(word: str) -> list[tuple[str, str]]:
    L = [[b, m.replace(SUKUN, "").replace(DAGGER_ALEF, "")] for b, m in split_letters(word)]
    # fathatan on final alif -> previous letter
    if len(L) >= 2 and L[-1][0] == "ا" and FATHATAN in L[-1][1]:
        L[-1][1] = L[-1][1].replace(FATHATAN, "")
        L[-2][1] += FATHATAN
    # definite article (with optional proclitic و/ف/ب/ك/ل)
    base = "".join(b for b, _ in L)
    for pre in ("", "و", "ف", "ب", "ك", "وب", "فب", "وال"[:0]):
        if base.startswith(pre + "ال") and len(base) > len(pre) + 3:
            i = len(pre)
            L[i][1] = ""          # alif
            L[i + 1][1] = ""      # lam
            if L[i + 2][0] in SUN_LETTERS:
                L[i + 2][1] = L[i + 2][1].replace(SHADDA, "")
            break
    if base.startswith("لل") and len(base) > 3:   # لِلْ...
        L[1][1] = ""
    for k in range(len(L) - 1):
        nb, nm = L[k + 1]
        if nm == "" and ((nb in "اى" and L[k][1] == FATHA) or (nb == "ي" and L[k][1] == KASRA) or (nb == "و" and L[k][1] == DAMMA)):
            L[k][1] = ""
    return [(b, "".join(sorted(m))) for b, m in L]


_GLOSS_FEAT = re.compile(r"\+?\[[^\]]*\]")


def clean_gloss(g: str | None) -> str | None:
    """CAMeL gloss 'lift;raise+he;it_<verb>' -> 'lift, raise (he/it)'."""
    if not g or "NO_ANALYSIS" in g or "TBA" in g:
        return None
    g = _GLOSS_FEAT.sub("", g).replace("_<verb>", "").replace("<verb>", "")
    parts = [x for x in g.split("+") if x]
    if not parts:
        return None
    main = max(parts, key=len)
    rest = [x for x in parts if x is not main]
    fix = lambda x: x.replace(";", ", ").replace("_", " ").strip(" ,")
    out = fix(main)
    if rest:
        out += " (" + "; ".join(fix(r).replace(", ", "/") for r in rest) + ")"
    return out or None

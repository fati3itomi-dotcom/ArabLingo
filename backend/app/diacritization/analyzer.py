"""All possible readings of a word, from the CAMeL Tools morphological analyzer.

This is what powers "similar written words with different pronunciations": the analyzer
lists every lexical reading of an undiacritized form (e.g. علم -> عَلَم flag, عِلْم knowledge,
عَلِمَ he knew, عَلَّمَ he taught, عُلِمَ it was known) with lemma, POS and an English gloss.
Readings are real database entries, not model guesses.
"""
from __future__ import annotations

import re
import threading
import unicodedata

from .arabic import clean_gloss, strip_diacritics

DB_BY_VARIETY = {"msa": "calima-msa-r13", "egy": "calima-egy-r13", "glf": "calima-glf-01", "lev": "calima-lev-01"}
_FEAT = re.compile(r"\+\[[^\]]*\]")
POS_LABELS = {"noun": "noun", "verb": "verb", "adj": "adjective", "prep": "preposition", "adv": "adverb",
              "noun_prop": "proper noun", "pron": "pronoun", "conj": "conjunction", "part": "particle",
              "noun_quant": "quantifier", "adj_comp": "comparative", "verb_pseudo": "pseudo-verb",
              "interj": "interjection", "noun_num": "number", "abbrev": "abbreviation"}


class MorphAnalyzer:
    _lock = threading.Lock()
    _cache: dict[str, object] = {}
    _lookups: dict[str, dict[str, float | None]] = {}

    def __init__(self, variety: str = "msa"):
        self.variety = variety if variety in DB_BY_VARIETY else "msa"

    def _an(self):
        from .engines import LOW_MEMORY_REASON, low_memory
        if low_memory():
            raise RuntimeError(LOW_MEMORY_REASON)
        with self._lock:
            if self.variety not in self._cache:
                from camel_tools.morphology.analyzer import Analyzer
                from camel_tools.morphology.database import MorphologyDB
                self._cache[self.variety] = Analyzer(MorphologyDB.builtin_db(DB_BY_VARIETY[self.variety]), backoff="NONE")
            return self._cache[self.variety]

    def available(self):
        from .engines import LOW_MEMORY_REASON, low_memory
        if low_memory():                       # each database needs ~400 MB of RAM
            return False, LOW_MEMORY_REASON
        try:
            from camel_tools.data import CATALOGUE
            path = CATALOGUE.get_dataset("MorphologyDB", DB_BY_VARIETY[self.variety]).path
            if path.exists():
                return True, None
        except Exception:
            pass
        return False, f"CAMeL morphology DB missing — run: camel_data -i morphology-db-{DB_BY_VARIETY[self.variety].replace('calima-', '')}"

    def readings(self, word: str, limit: int = 20) -> list[dict]:
        """Distinct lexical readings (lemma + POS + gloss), most frequent first."""
        plain = strip_diacritics(word)
        groups: dict[tuple, dict] = {}
        for a in self._an().analyze(plain):
            gloss = clean_gloss(a.get("gloss")) or ""
            d = unicodedata.normalize("NFC", a.get("diac", plain))
            lex = unicodedata.normalize("NFC", a.get("lex") or "")
            key = (lex, a.get("pos"))
            g = groups.get(key)
            score = float(a.get("pos_lex_logprob", -99) or -99)
            if g is None:
                gloss = gloss.split(" (")[0] if gloss else gloss
                groups[key] = {"diac": d, "lemma": lex, "pos": a.get("pos"),
                               "pos_label": POS_LABELS.get(a.get("pos"), a.get("pos")),
                               "gloss": gloss or None, "forms": [d], "logprob": score}
            else:
                core_new = gloss.split(" (")[0]
                cores = [x.split(" (")[0] for x in (g["gloss"] or "").split("; ")]
                if gloss and core_new not in cores:
                    g["gloss"] = f"{g['gloss']}; {core_new}" if g["gloss"] else core_new
                g["logprob"] = max(g["logprob"], score)
                if d not in g["forms"]:
                    g["forms"].append(d)
                if len(d) < len(g["diac"]):   # shortest form = pausal / without case ending
                    g["diac"] = d
        out = sorted(groups.values(), key=lambda g: -g["logprob"])
        return out[:limit]

    def lookup(self, word: str) -> float | None:
        """Best lexical log-probability (log10) of an undiacritized form, or None if the database has no
        analysis for it. Cached: the input checker calls this for many edit candidates."""
        plain = strip_diacritics(word)
        cache = self._lookups.setdefault(self.variety, {})
        if plain in cache:
            return cache[plain]
        best = None
        for a in self._an().analyze(plain):
            lp = a.get("lex_logprob")
            lp = float(lp) if lp is not None else -99.0
            best = lp if best is None else max(best, lp)
        if len(cache) > 200_000:
            cache.clear()
        cache[plain] = best
        return best

    def is_homograph(self, word: str) -> bool:
        """True when the same letters have readings with different pronunciations (lemma-level)."""
        lemmas = {strip_diacritics(r["lemma"] or "") + "|" + (r["lemma"] or "") for r in self.readings(word, 30)}
        return len({r.split("|")[1] for r in lemmas}) > 1

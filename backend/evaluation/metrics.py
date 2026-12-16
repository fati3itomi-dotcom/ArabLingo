"""Diacritization metrics (DER / WER, with and without case endings) and homograph accuracy.

Convention differences between engines are normalized on both gold and hypothesis before
scoring, so a system is not penalized for a spelling convention rather than a reading:
  * sukun is ignored (CAMeL omits it on the definite article, others vary)
  * the definite-article lam carries no mark, and the shadda of the first letter after
    a sun-letter article is ignored (CAMeL omits it; pronunciation is predictable)
  * the helper short vowel before a bare long vowel (fatha+ا/ى, kasra+ي, damma+و) is ignored
  * fathatan written on a final alif is moved to the preceding letter
  * dagger alef is ignored
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.diacritization.arabic import normalize_for_compare as normalize_word, strip_diacritics  # noqa: E402


def compare(gold: str, hyp: str):
    """Return per-word comparison rows: (gold_word, hyp_word, letters, errors, errors_no_ce, ok, ok_no_ce)."""
    gw, hw = gold.split(), hyp.split()
    rows = []
    # align by undiacritized form (engines may split/merge tokens differently)
    hmap = {}
    j = 0
    for i, g in enumerate(gw):
        gs = strip_diacritics(g)
        k = j
        while k < len(hw) and strip_diacritics(hw[k]) != gs:
            k += 1
        if k < len(hw):
            hmap[i] = hw[k]
            j = k + 1
    for i, g in enumerate(gw):
        G = normalize_word(g)
        h = hmap.get(i)
        if h is None:
            n = len(G)
            rows.append((g, None, n, n, max(n - 1, 0), False, False))
            continue
        H = normalize_word(h)
        if [b for b, _ in G] != [b for b, _ in H]:
            n = len(G)
            rows.append((g, h, n, n, max(n - 1, 0), False, False))
            continue
        errs = [gm != hm for (_, gm), (_, hm) in zip(G, H)]
        e, e_nce = sum(errs), sum(errs[:-1])
        rows.append((g, h, len(G), e, e_nce, e == 0, e_nce == 0))
    return rows

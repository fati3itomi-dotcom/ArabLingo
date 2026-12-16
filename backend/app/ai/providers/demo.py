"""PROTOTYPE DEMONSTRATION provider.

Returns hand-written fixture data for a handful of inputs so testers can see every result
screen before the real model is connected. It never pretends to be AI: every response is
marked demo=true by the API and the UI shows a 'Prototype demonstration' banner. Inputs
without a fixture get a clear 'no demo data' message instead of an invented answer.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ...diacritization.arabic import strip_diacritics
from ..base import AIProvider, IntegrationMissing
from ..schemas import AIDiacritization, AITranslation, AIWordDetails, DiacriticChoice

_FIX = json.loads((Path(__file__).with_name("demo_fixtures.json")).read_text(encoding="utf8"))["fixtures"]


def _norm(t: str) -> str:
    t = strip_diacritics(t).lower().strip()
    t = re.sub(r"[؟?!.,،]", "", t)
    t = t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    return re.sub(r"\s+", " ", t)


_INDEX = {}
for f in _FIX:
    for i in f["inputs"]:
        _INDEX[_norm(i)] = f


def _choices(lemmas: dict, tokens) -> list[DiacriticChoice]:
    out = []
    for idx, lemma in (lemmas or {}).items():
        tok = next((t for t in tokens if t.index == int(idx)), None)
        if not tok:
            continue
        cand = next((c for c in tok.candidates if c.lemma == lemma), None)
        if cand:
            out.append(DiacriticChoice(index=tok.index, candidate_id=cand.id, confidence=0.9,
                                       reason="demo fixture: lemma chosen by the development team"))
    return out


class DemoProvider(AIProvider):
    name = "demo"
    mode = "demo"

    def _find(self, text: str, target: str):
        f = _INDEX.get(_norm(text))
        if not f:
            raise IntegrationMissing(
                "ai", "Prototype demonstration mode: there is no demo data for this input, and no AI model is "
                      "connected. Try: وش ، مبسوط ، عساك طيب ، وش رأيك في الفكرة ، رفع الطلاب العلم في اليوم الوطني ، "
                      "قدم الضيف من السفر ، happy.",
                "Connect your AI provider (AI_PROVIDER=http) for real results.")
        want = "ar" if target.startswith("ar") else target
        if f["target"] != want:
            raise IntegrationMissing("ai", f"Demo data for this input exists only for target language '{f['target']}'.",
                                     "Switch the target language, or connect your AI provider.")
        return f

    def translate(self, req):
        f = self._find(req.text, req.target_language)
        data = AITranslation.model_validate(f["data"])
        data.diacritic_choices = _choices(f.get("diacritic_lemmas"), req.context.tokens)
        return data

    def word_details(self, req):
        f = self._find(req.word, req.target_language)
        d = AIWordDetails.model_validate({**f["data"], "word": req.word})
        d.diacritic_choices = _choices(f.get("diacritic_lemmas"), req.context.tokens)
        return d

    def check_input(self, req, timeout=None):
        raise IntegrationMissing("ai", "Prototype demonstration mode has no AI input review; only the local checker "
                                       "(CAMeL Tools morphology + keyboard/OCR rules) is used.",
                                 "Connect your AI provider for context-aware input review.")

    def resolve_diacritics(self, req):
        f = self._find(req.text, "en")
        return AIDiacritization(choices=_choices(f.get("diacritic_lemmas"), req.context.tokens),
                                clarification=AITranslation.model_validate(f["data"]).clarification)

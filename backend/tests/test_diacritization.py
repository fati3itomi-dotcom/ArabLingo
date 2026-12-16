from app.diacritization.analyzer import MorphAnalyzer
from app.diacritization.arabic import strip_diacritics
from app.diacritization.pipeline import PIPELINE, complete_marks
from app.ai.schemas import DiacriticChoice
from app.services.dialect_id import DialectService, dialect_markers


def test_analyzer_lists_homograph_readings():
    readings = MorphAnalyzer("msa").readings("علم")
    lemmas = {r["lemma"] for r in readings}
    assert {"عَلَم", "عِلْم", "عَلِم", "عَلَّم"} <= lemmas


def test_pipeline_flags_ambiguity_and_offers_both_readings():
    res = PIPELINE.run("رفع الطلاب العلم في اليوم الوطني", "msa")
    tok = res.tokens[2]
    assert tok.status == "ambiguous"
    lemmas = {c.lemma for c in tok.candidates}
    assert {"عَلَم", "عِلْم"} <= lemmas
    assert strip_diacritics(res.vocalized) == "رفع الطلاب العلم في اليوم الوطني"


def test_ai_choice_is_applied_and_validated():
    res = PIPELINE.run("رفع الطلاب العلم في اليوم الوطني", "msa")
    flag = next(c for c in res.tokens[2].candidates if c.lemma == "عَلَم")
    bad = [DiacriticChoice(index=2, candidate_id="nope", confidence=0.9),
           DiacriticChoice(index=1, diac="الطَّالِبُ", confidence=0.9),          # different letters -> rejected
           DiacriticChoice(index=2, candidate_id=flag.id, confidence=0.95)]
    rejected = PIPELINE.apply_ai(res, bad)
    assert len(rejected) == 2
    assert res.tokens[2].source == "ai"
    assert "الْعَلَمَ" in res.vocalized or "الْعَلَم" in res.vocalized


def test_dialect_without_model_is_not_diacritized():
    res = PIPELINE.run("وش رأيك في الفكرة", "glf")
    assert res.engine is None and res.vocalized is None
    assert any("No reliable automatic diacritizer" in n for n in res.notes)
    ok = PIPELINE.apply_ai_vocalized_dialect(res, "وِشْ رَأْيَكْ فِي الْفِكْرَة")
    assert ok and res.tokens[0].source == "ai_unverified"


def test_complete_marks():
    assert complete_marks("الطُلّابُ") == "الطُّلَّابُ"
    assert complete_marks("القَمَرُ") == "الْقَمَرُ"


def test_dialect_rule():
    d = DialectService()
    assert d.identify("رفع الطلاب العلم في اليوم الوطني")["variety"] == "msa"
    assert d.identify("شو بدك تاكل اليوم")["variety"] == "lev"
    assert d.identify("إزيك عامل إيه النهارده")["variety"] == "egy"
    assert d.identify("وش رأيك في الفكرة")["variety"] == "glf"
    assert dialect_markers("وش رأيك")[0]["word"] == "وش"

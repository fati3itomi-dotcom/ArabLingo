"""Input error detection ("Did you mean…?").

Part A runs everywhere: CAMeL Tools is replaced by a small fixed lexicon and the AI provider by a simulated
OpenRouter (httpx.MockTransport), so these tests need no model data and make no network request.
Part B repeats the required scenarios with the real CAMeL Tools morphology databases (skipped when absent).
"""
import json

import httpx
import pytest

from app.ai.providers.openai_compatible import OpenAICompatibleProvider
from app.services import input_check as ic

FAKE_KEY = "sk-or-test-NOT-A-REAL-KEY-123456"
MODEL = "vendor/some-model:free"

# word -> {database: log10 probability}
LEX = {w: {"msa": lp} for w, lp in {
    "ذهبت": -3.9, "ذهب": -3.9, "الى": -1.9, "المدرسة": -3.6, "المدربة": -3.6, "المدرة": -5.7, "صباحا": -4.0,
    "ابي": -3.5, "المستشفى": -3.7, "المستوى": -3.5, "الطالب": -3.5, "الطلاب": -3.4, "الطلب": -3.6, "البيت": -3.2,
    "الامتحان": -4.2, "كان": -2.0, "صعب": -4.0, "رفع": -3.8, "العلم": -3.3, "في": -1.5, "اليوم": -3.0,
    "الوطني": -3.6, "السلام": -3.4, "عليكم": -3.6, "حلو": -4.5, "مره": -4.0, "شوي": -4.4, "قرأت": -4.0,
    "الكتاب": -3.3, "علم": -3.2,
}.items()}
LEX.update({"تبي": {"glf": -4.0}, "تسوي": {"glf": -4.2, "msa": -5.5}, "عايز": {"egy": -3.9}, "ازيك": {"egy": -4.1}})


@pytest.fixture
def lexicon(monkeypatch):
    monkeypatch.setattr(ic.LocalChecker, "databases", lambda self: ["msa", "egy", "glf"])
    monkeypatch.setattr(ic.LocalChecker, "known", lambda self, w: dict(LEX.get(w, {})))
    monkeypatch.setattr(ic.DIALECT, "available", lambda: (False, "disabled in tests"))
    monkeypatch.setattr(ic, "get_provider", lambda: _NoAI())
    return ic


class _NoAI:
    name, mode = "none", "none"

    def check_input(self, *a, **k):
        raise AssertionError("AI must not be called when no provider is connected")


def ai(monkeypatch, handler):
    """Simulated OpenRouter provider for the input check; records every request body."""
    calls = []

    def h(req):
        body = json.loads(req.content)
        calls.append(body)
        out = handler(json.loads(body["messages"][1]["content"]))
        if isinstance(out, httpx.Response):
            return out
        return httpx.Response(200, json={"model": MODEL, "choices": [{"message": {"content": json.dumps(out)},
                                                                     "finish_reason": "stop"}]})
    p = OpenAICompatibleProvider(base_url="https://openrouter.test/api/v1", api_key=FAKE_KEY, model=MODEL,
                                 transport=httpx.MockTransport(h))
    monkeypatch.setattr(ic, "get_provider", lambda: p)
    return calls


def check(client, text, method="text", **kw):
    r = client.post("/api/input/check", json={"text": text, "input_method": method, "ui_language": "en", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def sug(r):
    return [(s["original"], s["suggestion"], s["error_type"]) for s in r["suggestions"]]


# ============================================================ A. required scenarios (local checker)
def test_mistyped_word_gets_a_suggestion_and_the_text_is_not_changed(client, lexicon):
    r = check(client, "ذهبت الى المدرشة صباحا")
    assert r["status"] == "suggestions" and r["id"]
    assert sug(r) == [("المدرشة", "المدرسة", "keyboard_typo")]
    assert r["original_text"] == "ذهبت الى المدرشة صباحا"            # never modified
    assert r["suggested_text"] == "ذهبت الى المدرسة صباحا"
    s = r["suggestions"][0]
    assert r["original_text"][s["start"]:s["end"]] == "المدرشة"
    assert s["confidence"] >= r["thresholds"]["min_confidence"] and s["source"] == "local"


def test_missing_letter_and_substituted_letter(client, lexicon):
    r = check(client, "ذهب ابي الى المستشى")
    assert sug(r) == [("المستشى", "المستشفى", "missing_letter")]
    r = check(client, "الامتحاب كان صعب")
    assert sug(r) == [("الامتحاب", "الامتحان", "substituted_letter")]


@pytest.mark.parametrize("text", ["وش تبي تسوي اليوم", "ازيك عايز ايه", "حلوووو مره شوي", "يبيلها"])
def test_valid_dialect_expressions_are_not_flagged(client, lexicon, text):
    LEX.setdefault("يبي", {"glf": -4.0})
    r = check(client, text)
    assert r["status"] in ("ok", "uncertain") and r["suggestions"] == [], r


def test_ambiguous_word_is_not_an_error(client, lexicon):
    for text in ("رفع الطلاب العلم في اليوم الوطني", "علم"):
        r = check(client, text)
        assert r["status"] == "ok" and r["suggestions"] == []


def test_ocr_recognition_mistakes(client, lexicon):
    r = check(client, "ذهب الطالت الى المدرشة", method="image")
    assert sug(r) == [("الطالت", "الطالب", "ocr_error"), ("المدرشة", "المدرسة", "ocr_error")]
    assert r["suggested_text"] == "ذهب الطالب الى المدرسة"


def test_wrong_keyboard_layout(client, lexicon):
    r = check(client, "hgsghl ugd;l")
    assert sug(r) == [("hgsghl ugd;l", "السلام عليكم", "keyboard_layout")]
    assert check(client, "hello world")["suggestions"] == []


def test_valid_text_and_uncertain_text_do_not_interrupt(client, lexicon):
    assert check(client, "قرأت الكتاب")["status"] == "ok"
    r = check(client, "زقطفون")                          # unknown, no plausible correction -> stay silent
    assert r["status"] in ("ok", "uncertain") and r["suggestions"] == [] and r["id"] is None


def test_threshold_is_configurable(client, lexicon, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "input_check_min_confidence", 0.99)
    r = check(client, "ذهبت الى المدرشة صباحا")
    assert r["suggestions"] == [] and r["status"] == "uncertain"


# ============================================================ A. decision + translation (original is preserved)
def test_accept_then_translate_keeps_original_for_comparison(client, lexicon):
    r = check(client, "ذهبت الى المدرشة صباحا")
    d = client.post(f"/api/input/check/{r['id']}/decision", json={"decision": "accept"}).json()
    assert d["decision"] == "accepted" and d["final_text"] == "ذهبت الى المدرسة صباحا"
    assert d["original_text"] == "ذهبت الى المدرشة صباحا"
    t = client.post("/api/translate", json={"text": d["final_text"], "input_check_id": r["id"]}).json()
    assert t["input"]["text"] == "ذهبت الى المدرسة صباحا"
    assert t["input_check"]["original_text"] == "ذهبت الى المدرشة صباحا"
    assert t["input_check"]["applied"][0]["suggestion"] == "المدرسة"
    stored = client.get(f"/api/results/{t['id']}").json()
    assert stored["input_check"]["original_text"] == "ذهبت الى المدرشة صباحا"
    log = client.get("/api/dashboard/input-checks", headers={"X-Dashboard-Token": "test-token"}).json()
    row = next(x for x in log if x["id"] == r["id"])
    assert row["decision"] == "accepted" and row["result_id"] == t["id"]


def test_keep_original_translates_the_original(client, lexicon):
    r = check(client, "ذهبت الى المدرشة صباحا")
    d = client.post(f"/api/input/check/{r['id']}/decision", json={"decision": "keep_original"}).json()
    assert d["decision"] == "kept_original" and d["final_text"] == "ذهبت الى المدرشة صباحا"
    t = client.post("/api/translate", json={"text": d["final_text"], "input_check_id": r["id"]}).json()
    assert t["input"]["text"] == "ذهبت الى المدرشة صباحا" and t["input_check"]["applied"] == []


def test_choose_an_alternative_and_partial_accept(client, lexicon):
    r = check(client, "ذهب الطالت الى المدرشة", method="image")
    first, second = r["suggestions"]
    alt = (first["alternatives"] or [None])[0]
    body = {"decision": "accept", "accepted_indices": [second["index"]]}
    d = client.post(f"/api/input/check/{r['id']}/decision", json=body).json()
    assert d["decision"] == "partially_accepted" and d["final_text"] == "ذهب الطالت الى المدرسة"
    if alt:
        d = client.post(f"/api/input/check/{r['id']}/decision",
                        json={"decision": "accept", "replacements": {str(first["index"]): alt}}).json()
        assert alt in d["final_text"]
    bad = client.post(f"/api/input/check/{r['id']}/decision",
                      json={"decision": "accept", "replacements": {str(first["index"]): "شيء آخر تماما"}})
    assert bad.status_code == 422
    assert client.post("/api/input/check/nope/decision", json={"decision": "accept"}).status_code == 404


def test_dismiss_records_back_to_editing(client, lexicon):
    r = check(client, "ذهبت الى المدرشة صباحا")
    d = client.post(f"/api/input/check/{r['id']}/decision", json={"decision": "dismiss"}).json()
    assert d["decision"] == "dismissed" and d["final_text"] is None


def test_translation_without_input_check_is_unchanged(client, lexicon):
    t = client.post("/api/translate", json={"text": "ذهبت الى المدرشة صباحا"}).json()
    assert t["input"]["text"] == "ذهبت الى المدرشة صباحا" and "input_check" not in t


# ============================================================ A. AI review (simulated OpenRouter)
def test_ai_confirms_local_candidate(client, lexicon, monkeypatch):
    def h(req):
        s = req["suspicious"][0]
        return {"suggestions": [{"index": s["index"], "original": s["word"], "suggestion": "",
                                 "candidate_id": s["candidates"][0]["id"], "error_type": "keyboard_typo", "confidence": 0.9}]}
    calls = ai(monkeypatch, h)
    r = check(client, "ذهبت الى المدرشة صباحا")
    assert sug(r) == [("المدرشة", "المدرسة", "keyboard_typo")]
    assert r["suggestions"][0]["source"] == "local+ai" and r["suggestions"][0]["confidence"] > 0.95
    body = calls[0]
    assert "response_format" not in body and body["provider"]["max_price"]["completion"] == 0
    assert "input reviewer" in body["messages"][0]["content"]
    sent = json.loads(body["messages"][1]["content"])
    assert sent["suspicious"][0]["word"] == "المدرشة" and sent["suspicious"][0]["candidates"][0]["text"] == "المدرسة"


def test_ai_can_declare_a_suspicious_word_valid_dialect(client, lexicon, monkeypatch):
    ai(monkeypatch, lambda req: {"valid_tokens": [{"index": req["suspicious"][0]["index"], "word": "المدرشة",
                                                   "kind": "dialect", "variety": "glf"}]})
    r = check(client, "ذهبت الى المدرشة صباحا")
    assert r["suggestions"] == [] and r["ai"]["valid_tokens"][0]["kind"] == "dialect"


def test_ai_rewrites_and_dialect_changes_are_rejected(client, lexicon, monkeypatch):
    def h(req):
        return {"suggestions": [
            {"index": 2, "original": "المدرشة", "suggestion": "الجامعة", "error_type": "typo", "confidence": 0.99},
            {"index": 0, "original": "وش", "suggestion": "ماذا", "error_type": "wrong_word", "confidence": 0.99}]}
    ai(monkeypatch, h)
    r = check(client, "وش الى المدرشة صباحا")
    assert all(s["suggestion"] not in ("الجامعة", "ماذا") for s in r["suggestions"])
    assert len(r["ai"]["rejected"]) == 2


def test_ai_real_word_error_needs_higher_confidence(client, lexicon, monkeypatch):
    def make(conf):
        return lambda req: {"suggestions": [{"index": 1, "original": "الطلب", "suggestion": "الطلاب",
                                             "error_type": "wrong_word", "confidence": conf}]}
    monkeypatch.setattr(ic.get_settings(), "input_check_ai", "always")
    ai(monkeypatch, make(0.8))
    assert check(client, "رفع الطلب العلم")["suggestions"] == []      # 0.8 < 0.85 for an existing word
    ai(monkeypatch, make(0.92))
    assert sug(check(client, "رفع الطلب العلم")) == [("الطلب", "الطلاب", "wrong_word")]


def test_ai_errors_fall_back_to_local_and_never_block(client, lexicon, monkeypatch):
    ai(monkeypatch, lambda req: httpx.Response(429, json={"error": {"message": "rate limited"}}))
    r = check(client, "ذهبت الى المدرشة صباحا")
    assert r["ai"]["status"] == "error" and "rate limited" in r["ai"]["message"]
    assert sug(r) == [("المدرشة", "المدرسة", "keyboard_typo")] and r["suggestions"][0]["source"] == "local"
    ai(monkeypatch, lambda req: "this is not json at all")
    assert check(client, "قرأت الكتاب")["status"] == "ok"


def test_ai_is_called_only_when_needed(client, lexicon, monkeypatch):
    calls = ai(monkeypatch, lambda req: {"suggestions": []})
    check(client, "قرأت الكتاب")                                     # all words known, typed: no AI request
    assert calls == []
    check(client, "قرأت الكتاب", method="image")                      # OCR: real-word errors are common -> review
    assert len(calls) == 1


def test_low_confidence_ocr_words_are_sent_for_review(client, lexicon, monkeypatch):
    calls = ai(monkeypatch, lambda req: {"suggestions": []})
    check(client, "ذهب الطالب", method="image", ocr_words=[{"text": "الطالب", "confidence": 0.31}])
    sent = json.loads(calls[0]["messages"][1]["content"])
    assert sent["suspicious"][0]["reasons"] == ["ocr_low_confidence"]


def test_edit_distance():
    assert ic.edit_distance("المدرشة", "المدرسة") == 1
    assert ic.edit_distance("ab", "ba") == 1
    assert ic.edit_distance("الطالت", "الجامعة") > 2


# ============================================================ B. real CAMeL Tools data
camel = pytest.mark.skipif(not ic.LocalChecker().databases(), reason="CAMeL Tools morphology databases not installed")


@camel
@pytest.mark.parametrize("text, method, expected", [
    ("ذهبت الى المدرشة صباحا", "text", [("المدرشة", "المدرسة")]),            # mistyped (neighbouring key)
    ("الامتحاب كان صعب", "text", [("الامتحاب", "الامتحان")]),                  # substituted letter
    ("ذهبت الى المستشى", "text", [("المستشى", "المستشفى")]),                  # missing letter
    ("ذهب الطالت الى المدرشة", "image", [("الطالت", "الطالب"), ("المدرشة", "المدرسة")]),   # OCR
    ("hgsghl ugd;l", "text", [("hgsghl ugd;l", "السلام عليكم")]),             # keyboard layout
    ("وش تبي تسوي اليوم", "text", []),                                         # Saudi / Gulf
    ("ازيك عامل ايه النهارده", "text", []),                                    # Egyptian
    ("كيفك شو عم تعمل", "text", []),                                           # Levantine
    ("حلوووو مره يبغالها شوي", "text", []),                                    # colloquial forms
    ("رفع الطلاب العلم في اليوم الوطني", "text", []),                          # homograph, valid
    ("علم", "text", []),
    ("قرأت الكتاب في المكتبه", "text", []),                                    # informal ه for ة
])
def test_real_camel_scenarios(client, monkeypatch, text, method, expected):
    monkeypatch.setattr(ic, "get_provider", lambda: _NoAI())
    r = check(client, text, method)
    assert [(s["original"], s["suggestion"]) for s in r["suggestions"]] == expected, r


def test_without_morphology_data_only_very_confident_ai_suggestions_are_shown(client, lexicon, monkeypatch):
    monkeypatch.setattr(ic.LocalChecker, "databases", lambda self: [])
    mk = lambda conf: (lambda req: {"suggestions": [{"index": 2, "original": "المدرشة", "suggestion": "المدرسة",
                                                     "error_type": "keyboard_typo", "confidence": conf}]})
    calls = ai(monkeypatch, mk(0.9))
    r = check(client, "ذهبت الى المدرشة صباحا")
    assert calls and r["local"]["analyzer_available"] is False and r["suggestions"] == []   # 0.9*0.9 < 0.85
    ai(monkeypatch, mk(0.98))
    r = check(client, "ذهبت الى المدرشة صباحا")
    assert sug(r) == [("المدرشة", "المدرسة", "keyboard_typo")]
    assert r["suggestions"][0]["source"] == "ai" and r["suggestions"][0]["verified"] is False

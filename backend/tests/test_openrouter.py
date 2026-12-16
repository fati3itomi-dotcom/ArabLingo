"""Offline tests for the OpenRouter (OpenAI-compatible) provider. OpenRouter is SIMULATED with
httpx.MockTransport — these tests prove the request/response handling, not that OpenRouter works."""
import json
import logging

import httpx
import pytest

from app.ai.base import ProviderError
from app.ai.providers.openai_compatible import OpenAICompatibleProvider, extract_json
from app.ai.schemas import DiacritizeRequest, LinguisticContext, TranslateRequest, WordDetailsRequest
from app.ai import openrouter_check

FAKE_KEY = "sk-or-test-NOT-A-REAL-KEY-123456"
MODEL = "vendor/some-model:free"


def make(handler, **kw):
    return OpenAICompatibleProvider(base_url="https://openrouter.test/api/v1", api_key=FAKE_KEY, model=MODEL,
                                    transport=httpx.MockTransport(handler), **kw)


def reply(content, **extra):
    return httpx.Response(200, json={"model": MODEL, "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                                     "usage": {"prompt_tokens": 900, "completion_tokens": 200}, **extra})


CTX = LinguisticContext(script="arabic")


def test_request_is_free_only_single_model_and_carries_the_contract():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["auth"], seen["body"] = str(req.url), req.headers["authorization"], json.loads(req.content)
        return reply(json.dumps({"translation": "Hello"}))
    out = make(handler, json_mode=True).translate(TranslateRequest(text="مرحبا", context=CTX))
    b = seen["body"]
    assert out.translation == "Hello"
    assert seen["url"] == "https://openrouter.test/api/v1/chat/completions"
    assert seen["auth"] == f"Bearer {FAKE_KEY}"
    assert b["model"] == MODEL and "models" not in b and "route" not in b          # no fallback to other models
    assert b["provider"]["max_price"] == {"prompt": 0, "completion": 0, "request": 0, "image": 0}
    assert b["response_format"] == {"type": "json_object"} and b["temperature"] == 0
    sys_msg, user_msg = b["messages"]
    assert "{{" not in sys_msg["content"] and "AITranslation" in sys_msg["content"] and "Homographs" in sys_msg["content"]
    assert json.loads(user_msg["content"])["text"] == "مرحبا"


def test_each_workflow_uses_its_own_prompt_and_schema():
    tasks = []

    def handler(req):
        sysmsg = json.loads(req.content)["messages"][0]["content"]
        if "AIDiacritization" in sysmsg:
            tasks.append("resolve")
            return reply(json.dumps({"choices": [{"index": 0, "candidate_id": "t0c1", "confidence": 0.9}]}))
        if "AIWordDetails" in sysmsg:
            tasks.append("word")
            return reply(json.dumps({"word": "وش", "translation": "what"}))
        tasks.append("translate")
        return reply(json.dumps({"translation": "x"}))
    p = make(handler)
    assert p.word_details(WordDetailsRequest(word="وش", context=CTX)).word == "وش"
    assert p.resolve_diacritics(DiacritizeRequest(text="العلم", context=CTX)).choices[0].candidate_id == "t0c1"
    p.translate(TranslateRequest(text="x", context=CTX))
    assert tasks == ["word", "resolve", "translate"]


def test_non_free_model_is_refused():
    with pytest.raises(ValueError, match=":free"):
        OpenAICompatibleProvider(base_url="https://x/api/v1", api_key=FAKE_KEY, model="vendor/paid-model")
    with pytest.raises(ValueError, match="AI_MODEL"):
        OpenAICompatibleProvider(base_url="https://x/api/v1", api_key=FAKE_KEY, model="")
    with pytest.raises(ValueError, match="AI_API_KEY"):
        OpenAICompatibleProvider(base_url="https://x/api/v1", api_key="", model=MODEL)


def test_registry_reports_misconfiguration_without_secrets(monkeypatch):
    from app import config
    from app.ai import registry
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("AI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("AI_MODEL", "vendor/paid-model")
    config.get_settings.cache_clear()
    registry.get_provider.cache_clear()
    try:
        p = registry.get_provider()
        assert p.health()["mode"] == "none" and ":free" in p.health()["error"]
        with pytest.raises(Exception) as e:
            p.translate(None)
        assert FAKE_KEY not in str(e.value.__dict__) and FAKE_KEY not in str(p.health())
    finally:
        config.get_settings.cache_clear()
        registry.get_provider.cache_clear()


def test_reply_parsing_tolerates_think_blocks_and_fences():
    assert extract_json("<think>reasoning…</think>\n```json\n{\"translation\": \"ok\"}\n```") == {"translation": "ok"}
    assert extract_json("Here it is: {\"a\": 1} thanks") == {"a": 1}
    with pytest.raises(ProviderError):
        extract_json("no json at all")


@pytest.mark.parametrize("status,needle", [(401, "invalid or missing API key"), (402, "would not be free"),
                                           (404, "no free endpoint"), (429, "rate limited")])
def test_http_errors_are_explained_and_never_leak_the_key(status, needle, caplog):
    caplog.set_level(logging.DEBUG)
    p = make(lambda req: httpx.Response(status, json={"error": {"message": "upstream says no"}}))
    with pytest.raises(ProviderError) as e:
        p.translate(TranslateRequest(text="x", context=CTX))
    assert needle in str(e.value)
    assert FAKE_KEY not in str(e.value) and FAKE_KEY not in caplog.text


def test_truncated_and_invalid_replies_are_rejected(caplog):
    caplog.set_level(logging.INFO)
    p = make(lambda req: httpx.Response(200, json={"choices": [{"message": {"content": "{\"transl"}, "finish_reason": "length"}]}))
    with pytest.raises(ProviderError, match="cut off"):
        p.translate(TranslateRequest(text="x", context=CTX))
    p = make(lambda req: reply(json.dumps({"confidence": "very high"})))
    with pytest.raises(ProviderError, match="schema"):
        p.translate(TranslateRequest(text="x", context=CTX))
    assert FAKE_KEY not in caplog.text


# ---------------------------------------------------------------- full /api/translate pipeline, isolated
# The endpoint test must not depend on CAMeL Tools data being installed on the test machine.
# Earlier it did: the mock OpenRouter handler looked for the token "العلم" and its "عَلَم" candidate with a
# bare next(). Without CAMeL data the pipeline sends no tokens, next() raised StopIteration inside the
# handler, and because the sync endpoint runs in an AnyIO worker thread the StopIteration surfaced as
# "RuntimeError: coroutine raised StopIteration". The fixture below replaces every CAMeL-backed component
# with a deterministic fake (and makes the real ones fail loudly if touched), and the handlers never raise.
SENTENCE = "رفع الطلاب العلم في اليوم الوطني"
FAKE_VOCALIZED = {"رفع": "رَفَعَ", "الطلاب": "الطُّلَّابُ", "في": "فِي", "اليوم": "الْيَوْمِ", "الوطني": "الْوَطَنِيِّ"}
KNOWLEDGE, FLAG = "العِلْمَ", "العَلَمَ"            # the engine's (wrong) first choice, and the right reading


@pytest.fixture
def isolated_linguistics(monkeypatch):
    """Deterministic stand-ins for CAMeL BERT, Mishkal, the morphology DB and dialect ID."""
    from app.diacritization import engines, pipeline
    from app.diacritization.analyzer import MorphAnalyzer
    from app.diacritization.engines import EngineOutput, TokenResult, WordReading
    from app.services import translate as svc
    from app.services.dialect_id import DialectService

    def forbidden(*a, **k):
        raise AssertionError("a real CAMeL Tools model was used in an isolated test")
    monkeypatch.setattr(engines._CamelBase, "diacritize", forbidden)
    monkeypatch.setattr(MorphAnalyzer, "_an", forbidden)
    monkeypatch.setattr(DialectService, "_m", forbidden)

    class FakeBert(engines.Engine):
        name, label, variety = "fake-bert-msa", "Fake BERT (test)", "msa"

        def available(self):
            return True, None

        def diacritize(self, text):
            toks = []
            for w in pipeline.tokenize(text):
                if w == "العلم":   # two lemmas tie for the top score -> status "ambiguous"
                    alts = [WordReading(KNOWLEDGE, 0.5, "عِلْم", "noun", "knowledge"),
                            WordReading(FLAG, 0.5, "عَلَم", "noun", "flag")]
                    toks.append(TokenResult(w, KNOWLEDGE, True, alts))
                else:
                    d = FAKE_VOCALIZED.get(w, w)
                    toks.append(TokenResult(w, d, w in FAKE_VOCALIZED, [WordReading(d, 1.0, w, "noun", w)]))
            return EngineOutput(self.name, text, toks, 1)

    class Unavailable(engines.Engine):
        name = "fake-unavailable"

        def available(self):
            return False, "disabled in tests"

    class FakeAnalyzer:
        variety = "msa"

        def available(self):
            return True, None

        def readings(self, word, limit=20):
            if word != "العلم":
                return []
            rows = [(KNOWLEDGE, "عِلْم", "knowledge"), (FLAG, "عَلَم", "flag"), ("عَلِمَ", "عَلِم", "he knew")]
            return [{"diac": d, "lemma": l, "pos": "noun" if l != "عَلِم" else "verb", "pos_label": "noun",
                     "gloss": g, "forms": [d]} for d, l, g in rows][:limit]

    monkeypatch.setitem(engines.REGISTRY, "camel-bert-msa", FakeBert())
    monkeypatch.setitem(engines.REGISTRY, "mishkal", Unavailable())
    monkeypatch.setitem(pipeline.PIPELINE.analyzers, "msa", FakeAnalyzer())
    monkeypatch.setattr(svc.DIALECT, "available", lambda: (False, "disabled in tests"))
    return svc


def test_translate_endpoint_end_to_end_with_simulated_openrouter(client, monkeypatch, isolated_linguistics):
    """The real /api/translate flow: local pipeline -> evidence -> provider -> validation -> AI choice applied."""
    sent = []

    def handler(req):                                  # must never raise (see note above)
        body = json.loads(json.loads(req.content)["messages"][1]["content"])
        sent.append(body)
        tok = next((t for t in body["context"]["tokens"] if t["word"] == "العلم"), None)
        flag = next((c for c in (tok or {}).get("candidates", []) if c["lemma"] == "عَلَم"), None)
        choices = [{"index": tok["index"], "candidate_id": flag["id"], "confidence": 0.95}] if tok and flag else []
        return reply(json.dumps({"translation": "The students raised the flag on National Day.",
                                 "detected_variety": "msa", "diacritic_choices": choices}))
    monkeypatch.setattr(isolated_linguistics, "get_provider", lambda: make(handler))

    resp = client.post("/api/translate", json={"text": SENTENCE, "target_language": "en"})
    assert resp.status_code == 200, resp.text
    r = resp.json()

    # what the pipeline sent to the (simulated) model
    assert len(sent) == 1
    toks = sent[0]["context"]["tokens"]
    assert [t["word"] for t in toks] == ["رفع", "الطلاب", "العلم", "في", "اليوم", "الوطني"]
    alam = toks[2]
    assert alam["status"] == "ambiguous" and alam["engine_choice"] == KNOWLEDGE
    assert {"عِلْم", "عَلَم"} <= {c["lemma"] for c in alam["candidates"]}
    assert all(t["status"] == "confident" for i, t in enumerate(toks) if i != 2)

    # what came back to the app
    assert r["ai"]["status"] == "ok" and r["demo"] is False and not r["ai"].get("rejected_choices")
    assert r["ai"]["data"]["translation"] == "The students raised the flag on National Day."
    sd = r["source_diacritization"]
    assert r["pipeline_error"] is None and sd["engine"] == "fake-bert-msa" and sd["ai_applied"] is True
    assert sd["tokens"][2]["source"] == "ai" and sd["ambiguous_tokens"] == []
    assert sd["vocalized"] == "رَفَعَ الطُّلَّابُ الْعَلَمَ فِي الْيَوْمِ الْوَطَنِيِّ"     # AI choice + completed marks
    assert [h["word"] for h in r["homographs"]] == ["العلم"]
    assert r["provider"]["model"] == MODEL and r["provider"]["free_only"] is True
    assert isinstance(r["id"], str) and r["id"]                                   # result was persisted


def test_translate_endpoint_without_any_camel_data(client, monkeypatch, isolated_linguistics):
    """No diacritizer at all: the app still asks the model, reports the missing pipeline, invents nothing."""
    from app.diacritization import engines
    monkeypatch.setitem(engines.REGISTRY, "camel-bert-msa", engines.REGISTRY["mishkal"])   # the 'unavailable' fake
    sent = []

    def handler(req):
        sent.append(json.loads(json.loads(req.content)["messages"][1]["content"]))
        return reply(json.dumps({"translation": "The students raised the flag on National Day."}))
    monkeypatch.setattr(isolated_linguistics, "get_provider", lambda: make(handler))

    resp = client.post("/api/translate", json={"text": SENTENCE, "target_language": "en"})
    assert resp.status_code == 200, resp.text
    r = resp.json()
    assert sent and sent[0]["context"]["tokens"] == []
    assert r["ai"]["status"] == "ok" and r["source_diacritization"] is None
    assert r["pipeline_error"] == "disabled in tests" and r["homographs"] == []


def test_mock_handler_errors_surface_as_provider_errors_not_stopiteration(client, monkeypatch, isolated_linguistics):
    """Guard for the original failure mode: an unexpected reply shape is reported, the endpoint does not crash."""
    monkeypatch.setattr(isolated_linguistics, "get_provider",
                        lambda: make(lambda req: httpx.Response(200, json={"unexpected": True})))
    r = client.post("/api/translate", json={"text": SENTENCE, "target_language": "en"})
    assert r.status_code == 200
    assert r.json()["ai"]["status"] == "error" and "unexpected shape" in r.json()["ai"]["message"]


def test_preflight_model_check():
    models = [{"id": MODEL, "name": "Some model (free)", "context_length": 128000,
               "pricing": {"prompt": "0", "completion": "0", "request": "0"},
               "supported_parameters": ["max_tokens", "temperature", "response_format"],
               "architecture": {"output_modalities": ["text"]}},
              {"id": "vendor/paid:free", "pricing": {"prompt": "0.000001", "completion": "0"}, "supported_parameters": ["max_tokens"]}]
    assert openrouter_check.check_model(models, MODEL) is True
    assert openrouter_check.check_model(models, "vendor/paid:free") is False       # priced despite the suffix
    assert openrouter_check.check_model(models, "vendor/missing:free") is False
    assert openrouter_check.check_model(models, "vendor/paid-model") is False


# ---------------------------------------------------------------- JSON mode off (Nemotron 3 Ultra :free)
NEMOTRON = "nvidia/nemotron-3-ultra-550b-a55b:free"


def test_json_mode_is_off_by_default_in_settings_and_provider():
    from app.config import Settings
    assert Settings(_env_file=None).ai_json_mode is False
    p = OpenAICompatibleProvider(base_url="https://openrouter.test/api/v1", api_key=FAKE_KEY, model=NEMOTRON)
    assert p.json_mode is False and p.health()["json_mode"] is False


def test_nemotron_request_body_has_no_response_format_in_any_workflow():
    """With AI_JSON_MODE=false, no workflow may send response_format; the free-only guard stays."""
    bodies = []
    answers = iter([json.dumps({"translation": "Hello"}),
                    json.dumps({"word": "العلم"}),
                    json.dumps({"choices": []})])

    def handler(req):
        bodies.append(json.loads(req.content))
        return reply(next(answers))
    p = OpenAICompatibleProvider(base_url="https://openrouter.test/api/v1", api_key=FAKE_KEY, model=NEMOTRON,
                                 json_mode=False, transport=httpx.MockTransport(handler))
    p.translate(TranslateRequest(text="مرحبا", context=CTX))
    p.word_details(WordDetailsRequest(word="العلم", sentence="رفع الطلاب العلم", context=CTX))
    p.resolve_diacritics(DiacritizeRequest(text="رفع الطلاب العلم", context=CTX))
    assert len(bodies) == 3
    for b in bodies:
        assert "response_format" not in b
        assert b["model"] == NEMOTRON and "models" not in b
        assert b["provider"]["max_price"] == {"prompt": 0, "completion": 0, "request": 0, "image": 0}
    assert p.build_body("translate", "{}").keys() >= {"model", "messages", "max_tokens", "provider"}


@pytest.mark.parametrize("content, needle", [
    ("Sure! The translation is: Hello", "no JSON object"),             # prose, no JSON at all
    ("{\"translation\": \"Hello\"", "no JSON object"),                      # truncated JSON
    ('["Hello"]', "not an object"),                                     # JSON but not an object
    ('{"translation": 42, "confidence": 7}', "does not match the schema"),  # wrong types / out of range
])
def test_without_json_mode_malformed_replies_are_still_rejected(content, needle):
    p = OpenAICompatibleProvider(base_url="https://openrouter.test/api/v1", api_key=FAKE_KEY, model=NEMOTRON,
                                 json_mode=False, transport=httpx.MockTransport(lambda r: reply(content)))
    with pytest.raises(ProviderError, match=needle):
        p.translate(TranslateRequest(text="مرحبا", context=CTX))


def test_without_json_mode_fenced_json_with_prose_is_accepted():
    content = "Here you go:\n```json\n" + json.dumps({"translation": "Hello", "confidence": 0.8}) + "\n```"
    p = OpenAICompatibleProvider(base_url="https://openrouter.test/api/v1", api_key=FAKE_KEY, model=NEMOTRON,
                                 json_mode=False, transport=httpx.MockTransport(lambda r: reply(content)))
    assert p.translate(TranslateRequest(text="مرحبا", context=CTX)).translation == "Hello"


def test_preflight_fails_if_json_mode_is_on_for_a_model_without_response_format():
    models = [{"id": NEMOTRON, "name": "NVIDIA Nemotron 3 Ultra (free)", "context_length": 262144,
               "pricing": {"prompt": "0", "completion": "0"},
               "supported_parameters": ["max_tokens", "temperature", "reasoning"],   # no response_format
               "architecture": {"output_modalities": ["text"]}}]
    assert openrouter_check.check_model(models, NEMOTRON, json_mode=False) is True
    assert openrouter_check.check_model(models, NEMOTRON, json_mode=True) is False


def test_env_example_disables_json_mode_and_holds_no_real_key():
    from pathlib import Path
    from dotenv import dotenv_values
    env = dotenv_values(Path(__file__).resolve().parents[1] / ".env.example")
    assert env["AI_JSON_MODE"] == "false"
    assert env["AI_MODEL"] == NEMOTRON
    assert env["AI_API_KEY"] == "replace-with-your-openrouter-key"

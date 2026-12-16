"""Offline tests for the Anthropic Claude provider. The Claude API is SIMULATED with httpx.MockTransport —
these tests prove the request/response handling, not that a real key or the real API works."""
import json
import logging

import httpx
import pytest

from app.ai import anthropic_check, registry
from app.ai.base import IntegrationMissing, ProviderError
from app.ai.providers.anthropic_provider import API_VERSION, DEFAULT_MODEL, AnthropicProvider
from app.ai.schemas import (DiacritizeRequest, InputCheckRequest, LinguisticContext, TranslateRequest,
                            WordDetailsRequest)
from tests.test_openrouter import SENTENCE, isolated_linguistics  # noqa: F401  (pytest fixture)

FAKE_KEY = "sk-ant-test-NOT-A-REAL-KEY-987654"
CTX = LinguisticContext(script="arabic")


def reply(text, stop="end_turn", thinking=True):
    content = ([{"type": "thinking", "thinking": "", "signature": "sig"}] if thinking else []) + [{"type": "text", "text": text}]
    return httpx.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": DEFAULT_MODEL,
                                     "content": content, "stop_reason": stop,
                                     "usage": {"input_tokens": 1200, "output_tokens": 300}})


def make(handler, **kw):
    return AnthropicProvider(api_key=FAKE_KEY, base_url="https://anthropic.test", transport=httpx.MockTransport(handler), **kw)


def test_default_model_is_claude_haiku_5_5():
    from app.config import Settings
    assert DEFAULT_MODEL == "claude-haiku-5-5" and Settings(_env_file=None).anthropic_model == "claude-haiku-5-5"


def test_request_follows_the_messages_api_and_haiku_5_5_rules():
    seen = {}

    def h(req: httpx.Request):
        seen["url"], seen["headers"], seen["body"] = str(req.url), dict(req.headers), json.loads(req.content)
        return reply(json.dumps({"translation": "Hello"}))
    out = make(h).translate(TranslateRequest(text="مرحبا", context=CTX))
    b, hd = seen["body"], seen["headers"]
    assert out.translation == "Hello"
    assert seen["url"] == "https://anthropic.test/v1/messages"
    assert hd["x-api-key"] == FAKE_KEY and hd["anthropic-version"] == API_VERSION == "2026-10-21"
    assert b["model"] == "claude-haiku-5-5" and b["max_tokens"] == 4000
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(b)          # rejected / not needed on Haiku 5.5
    assert b["output_config"] == {"effort": "low"}
    assert b["messages"][-1]["role"] == "user" and len(b["messages"]) == 1     # no assistant prefill
    assert "AITranslation" in b["system"] and "{{" not in b["system"]
    assert json.loads(b["messages"][0]["content"])["text"] == "مرحبا"
    assert FAKE_KEY not in json.dumps(b)                                       # key only in the header


def test_every_workflow_uses_its_prompt_and_schema():
    tasks = []

    def h(req):
        system = json.loads(req.content)["system"]
        if "AIInputCheck" in system:
            tasks.append("check")
            return reply(json.dumps({"suggestions": []}))
        if "AIDiacritization" in system:
            tasks.append("resolve")
            return reply(json.dumps({"choices": [{"index": 0, "candidate_id": "t0c1", "confidence": 0.9}]}))
        if "AIWordDetails" in system:
            tasks.append("word")
            return reply(json.dumps({"word": "وش", "translation": "what"}))
        tasks.append("translate")
        return reply(json.dumps({"translation": "x"}))
    p = make(h)
    assert p.word_details(WordDetailsRequest(word="وش", context=CTX)).word == "وش"
    assert p.resolve_diacritics(DiacritizeRequest(text="العلم", context=CTX)).choices[0].candidate_id == "t0c1"
    assert p.check_input(InputCheckRequest(text="المدرشة"), timeout=5).suggestions == []
    p.translate(TranslateRequest(text="x", context=CTX))
    assert tasks == ["word", "resolve", "check", "translate"]


def test_thinking_blocks_are_ignored_and_only_text_is_parsed():
    p = make(lambda r: reply('```json\n{"translation": "The flag"}\n```', thinking=True))
    assert p.translate(TranslateRequest(text="العلم", context=CTX)).translation == "The flag"


@pytest.mark.parametrize("resp, needle", [
    (reply("", stop="max_tokens"), "cut off"),
    (reply("I can't help with that.", stop="refusal"), "declined"),
    (reply("no json here"), "no JSON object"),
    (reply('{"translation": 5, "confidence": 3}'), "does not match the schema"),
    (httpx.Response(200, json={"unexpected": True}), "unexpected shape"),
])
def test_bad_replies_are_rejected(resp, needle):
    with pytest.raises(ProviderError, match=needle):
        make(lambda r: resp).translate(TranslateRequest(text="x", context=CTX))


@pytest.mark.parametrize("status, needle", [(401, "invalid or missing ANTHROPIC_API_KEY"), (404, "model not found"),
                                            (429, "rate limit"), (529, "overloaded"), (400, "credit balance")])
def test_http_errors_are_explained_and_never_leak_the_key(status, needle, caplog):
    body = {"type": "error", "error": {"type": "x", "message": f"echo {FAKE_KEY}"}}
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ProviderError) as e:
        make(lambda r: httpx.Response(status, json=body)).translate(TranslateRequest(text="x", context=CTX))
    assert needle in str(e.value) and FAKE_KEY not in str(e.value)
    assert FAKE_KEY not in caplog.text


def test_successful_call_logs_tokens_but_not_the_key_or_text(caplog):
    caplog.set_level(logging.INFO, logger="arablingo.ai")
    make(lambda r: reply(json.dumps({"translation": "secret text"}))).translate(TranslateRequest(text="نص خاص", context=CTX))
    assert "input_tokens=1200" in caplog.text
    assert FAKE_KEY not in caplog.text and "نص خاص" not in caplog.text and "secret text" not in caplog.text


def test_registry_wiring_and_misconfiguration(monkeypatch):
    s = registry.get_settings()
    monkeypatch.setattr(s, "ai_provider", "anthropic")
    monkeypatch.setattr(s, "anthropic_api_key", "")
    registry.get_provider.cache_clear()
    try:
        p = registry.get_provider()
        assert p.health()["mode"] == "none" and "ANTHROPIC_API_KEY" in p.health()["error"]
        with pytest.raises(IntegrationMissing):
            p.translate(TranslateRequest(text="x", context=CTX))
        monkeypatch.setattr(s, "anthropic_api_key", FAKE_KEY)
        registry.get_provider.cache_clear()
        p = registry.get_provider()
        assert isinstance(p, AnthropicProvider)
        h = p.health()
        assert h == {"name": "anthropic", "mode": "live", "model": "claude-haiku-5-5", "effort": "low",
                     "url": "https://api.anthropic.com"} and FAKE_KEY not in json.dumps(h)
    finally:
        registry.get_provider.cache_clear()


def test_invalid_effort_is_refused():
    with pytest.raises(ValueError):
        AnthropicProvider(api_key=FAKE_KEY, effort="extreme")


def test_translate_endpoint_end_to_end_with_simulated_claude(client, monkeypatch, isolated_linguistics):  # noqa: F811
    """/api/translate: CAMeL-style evidence (isolated fake) -> Claude (simulated) -> validation -> choice applied."""
    def h(req):
        body = json.loads(json.loads(req.content)["messages"][0]["content"])
        tok = next((t for t in body["context"]["tokens"] if t["word"] == "العلم"), None)
        flag = next((c for c in (tok or {}).get("candidates", []) if c["lemma"] == "عَلَم"), None)
        choices = [{"index": tok["index"], "candidate_id": flag["id"], "confidence": 0.95}] if tok and flag else []
        return reply(json.dumps({"translation": "The students raised the flag on National Day.",
                                 "diacritic_choices": choices}))
    monkeypatch.setattr(isolated_linguistics, "get_provider", lambda: make(h))
    r = client.post("/api/translate", json={"text": SENTENCE, "target_language": "en"}).json()
    assert r["ai"]["status"] == "ok" and r["provider"]["name"] == "anthropic"
    assert r["source_diacritization"]["vocalized"] == "رَفَعَ الطُّلَّابُ الْعَلَمَ فِي الْيَوْمِ الْوَطَنِيِّ"
    assert FAKE_KEY not in json.dumps(r)


def test_preflight_model_check(monkeypatch):
    calls = []

    def fake_get(url, headers, timeout):
        calls.append((url, headers))
        if url.endswith("/claude-haiku-5-5"):
            return httpx.Response(200, json={"id": "claude-haiku-5-5", "display_name": "Claude Haiku 5.5"})
        return httpx.Response(404, json={})
    monkeypatch.setattr(anthropic_check.httpx, "get", fake_get)
    assert anthropic_check.check_model("https://api.anthropic.com", FAKE_KEY, "claude-haiku-5-5") is True
    assert anthropic_check.check_model("https://api.anthropic.com", FAKE_KEY, "claude-nope") is False
    assert anthropic_check.check_model("https://api.anthropic.com", "", "claude-haiku-5-5") is False
    assert calls[0][1]["anthropic-version"] == "2026-10-21"

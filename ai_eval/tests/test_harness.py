"""Self-tests for the evaluation harness. Fully offline: provider APIs are simulated with
httpx.MockTransport. These tests check the harness, they do NOT evaluate any AI model."""
import json
import sys
from pathlib import Path

import httpx
import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import adapters  # noqa: E402
import run  # noqa: E402
import score  # noqa: E402

CASES = {c["id"]: c for c in json.loads((HERE / "dataset" / "cases.json").read_text(encoding="utf8"))["cases"]}
FROZEN = {json.loads(l)["id"]: json.loads(l) for l in (HERE / "dataset" / "requests.frozen.jsonl").read_text(encoding="utf8").splitlines()}


def test_dataset_is_consistent():
    assert len(CASES) == len(FROZEN) >= 50
    for cid, c in CASES.items():
        f = FROZEN[cid]
        assert f["request"]["text"] == c["input"].strip()
        if (c.get("gold") or {}).get("target"):
            assert f["gold_lemma_offered"] is True, cid
        if (c.get("gold") or {}).get("vocalized"):
            assert score.norm_ar(c["gold"]["vocalized"]) == score.norm_ar(c["input"]), cid


def test_frozen_requests_validate_against_app_schema():
    sys.path.insert(0, str(HERE.parent / "backend"))
    from app.ai.schemas import TranslateRequest
    for f in FROZEN.values():
        TranslateRequest.model_validate(f["request"])


def test_gold_reply_scores_perfectly_and_wrong_reading_is_caught():
    c, f = CASES["HG01"], FROZEN["HG01"]
    gold = adapters.gold_answer(c, f)
    s = score.score_reply(c, f, {"parsed": gold, "ok": True})
    assert s["target_reading_correct"] and s["d_translation"] == 1.0
    tok = next(t for t in f["request"]["context"]["tokens"] if t["index"] == f["target_index"])
    wrong = next(x for x in tok["candidates"] if x["lemma"] != c["gold"]["target"]["lemma"])
    bad = dict(gold, diacritic_choices=[{"index": tok["index"], "candidate_id": wrong["id"], "confidence": .9}],
               translation="The students raised knowledge on National Day.")
    s2 = score.score_reply(c, f, {"parsed": bad, "ok": True})
    assert s2["target_reading_correct"] is False and s2["wrong_sense_words"] == ["knowledge"]


def test_homograph_listed_as_synonym_is_penalized():
    c, f = CASES["CL01"], FROZEN["CL01"]
    a = adapters.gold_answer(c, f) | {"synonyms": [{"word": "عَلَم"}]}
    assert score.score_reply(c, f, {"parsed": a, "ok": True})["d_synonyms"] == 0.0


def test_schema_violation_scores_zero_only_on_applicable_dims():
    c, f = CASES["MS01"], FROZEN["MS01"]
    s = score.score_reply(c, f, {"parsed": {"translation": "x", "confidence": "high"}, "ok": True})
    assert s["schema_valid"] is False and s["d_translation"] == 0.0 and "d_regional" not in s


def _cfg(kind, **kw):
    return {"name": "p", "kind": kind, "base_url": "https://x.test/v1", "model": "m", "api_key_env": "T_KEY",
            "temperature": 0, "max_retries": 1, **kw}


def test_openai_compatible_request_and_parsing(monkeypatch):
    monkeypatch.setenv("T_KEY", "sk-test")
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["auth"], seen["body"] = str(req.url), req.headers["authorization"], json.loads(req.content)
        reply = adapters.gold_answer(CASES["SA01"], FROZEN["SA01"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(reply, ensure_ascii=False) + "\n```"}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 1200, "completion_tokens": 300}})
    a = adapters.make(_cfg("openai_compatible"), httpx.MockTransport(handler))
    r = a.call(FROZEN["SA01"]["request"], CASES["SA01"], FROZEN["SA01"])
    assert seen["url"] == "https://x.test/v1/chat/completions" and seen["auth"] == "Bearer sk-test"
    assert seen["body"]["messages"][0]["role"] == "system" and "AITranslation" in seen["body"]["messages"][0]["content"]
    assert json.loads(seen["body"]["messages"][1]["content"]) == FROZEN["SA01"]["request"]
    assert seen["body"]["temperature"] == 0 and seen["body"]["response_format"] == {"type": "json_object"}
    assert r.parsed["translation"] == "What do you want?" and r.input_tokens == 1200 and not r.usage_estimated


def test_anthropic_request_and_parsing(monkeypatch):
    monkeypatch.setenv("T_KEY", "ak-test")
    seen = {}

    def handler(req):
        seen["url"], seen["key"], seen["ver"], seen["body"] = str(req.url), req.headers["x-api-key"], req.headers["anthropic-version"], json.loads(req.content)
        reply = adapters.gold_answer(CASES["EG01"], FROZEN["EG01"])
        return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(reply, ensure_ascii=False)}],
                                         "usage": {"input_tokens": 1500, "output_tokens": 350}, "stop_reason": "end_turn"})
    a = adapters.make(_cfg("anthropic", base_url="https://api.x.test"), httpx.MockTransport(handler))
    r = a.call(FROZEN["EG01"]["request"], CASES["EG01"], FROZEN["EG01"])
    assert seen["url"] == "https://api.x.test/v1/messages" and seen["key"] == "ak-test" and seen["ver"] == "2023-06-01"
    assert "system" in seen["body"] and seen["body"]["messages"][0]["role"] == "user"
    assert r.parsed["detected_variety"] == "egy" and r.output_tokens == 350


def test_arablingo_contract_and_retry_on_429(monkeypatch):
    monkeypatch.setenv("T_KEY", "k")
    calls = {"n": 0}
    monkeypatch.setattr(adapters.time, "sleep", lambda s: None)

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, json={"error": "rate limited"})
        assert str(req.url) == "https://x.test/v1/translate"
        return httpx.Response(200, json=adapters.gold_answer(CASES["MS02"], FROZEN["MS02"]))
    a = adapters.make(_cfg("arablingo_http"), httpx.MockTransport(handler))
    r = a.call(FROZEN["MS02"]["request"], CASES["MS02"], FROZEN["MS02"])
    assert r.ok and r.attempts == 2 and r.usage_estimated


def test_missing_key_blocks_the_run_and_dry_run_needs_no_key(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("T_KEY", raising=False)
    cfg = tmp_path / "p.json"
    cfg.write_text(json.dumps({"providers": [_cfg("openai_compatible")]}))
    run.main(["--config", str(cfg), "--dry-run", "--limit", "1"])
    out = capsys.readouterr().out
    assert "Bearer ***" in out and "environment variable T_KEY is not set" in out
    with pytest.raises(SystemExit):
        run.main(["--config", str(cfg), "--limit", "1", "--out", str(tmp_path / "r")])
    assert not (tmp_path / "r").exists()


def test_keys_in_config_are_refused(tmp_path):
    cfg = tmp_path / "p.json"
    cfg.write_text(json.dumps({"providers": [_cfg("openai_compatible", api_key="sk-oops")]}))
    with pytest.raises(SystemExit):
        run.main(["--config", str(cfg), "--dry-run"])


def test_selftest_end_to_end(tmp_path):
    out = tmp_path / "run"
    run.main(["--config", str(HERE / "providers.selftest.json"), "--out", str(out), "--limit", "12", "--repeats", "1"])
    score.main([str(out), "--config", str(HERE / "providers.selftest.json")])
    s = json.loads((out / "scores.json").read_text())
    assert s["meta"]["simulated"] is True
    assert s["providers"]["mock_gold"]["overall"] > s["providers"]["mock_weak"]["overall"]
    assert "NOT A MODEL EVALUATION" in (out / "REPORT.md").read_text()
    assert (out / "human_review.csv").exists() and (out / "human_review_key.json").exists()

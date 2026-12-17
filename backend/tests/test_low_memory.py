"""LOW_MEMORY=true (small servers such as Render free, 512 MB): no CAMeL BERT/MLE, morphology databases or
MADAR model are loaded; Mishkal is the local MSA diacritizer and the AI (simulated here) resolves the rest.
The default mode (LOW_MEMORY=false, used on the developer's machine) is covered by every other test file."""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import httpx
import pytest

from app.ai.providers.anthropic_provider import AnthropicProvider
from app.config import get_settings
from app.diacritization.analyzer import MorphAnalyzer
from app.diacritization.engines import REGISTRY
from app.diacritization.pipeline import PIPELINE
from app.services import input_check as ic
from app.services import translate as svc

BACKEND = Path(__file__).resolve().parents[1]
FAKE_KEY = "sk-ant-test-NOT-A-REAL-KEY-000111"
SENTENCE = "رفع الطلاب العلم في اليوم الوطني"


@pytest.fixture
def low(monkeypatch):
    monkeypatch.setattr(get_settings(), "low_memory", True)
    monkeypatch.setattr(ic.LOCAL, "_avail", {})
    yield
    ic.LOCAL._avail = {}


def claude(handler):
    def h(req):
        out = handler(json.loads(json.loads(req.content)["messages"][0]["content"]))
        return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(out)}],
                                         "stop_reason": "end_turn", "usage": {}})
    return AnthropicProvider(api_key=FAKE_KEY, base_url="https://anthropic.test", transport=httpx.MockTransport(h))


def test_heavy_models_are_reported_disabled(client, low):
    for name in ("camel-bert-msa", "camel-bert-egy", "camel-mle-msa", "camel-mle-egy", "shakkala"):
        ok, why = REGISTRY[name].available()
        assert not ok and "LOW_MEMORY" in why
    assert REGISTRY["mishkal"].available()[0]
    assert not PIPELINE.analyzer("msa").available()[0] and not svc.DIALECT.available()[0]
    with pytest.raises(RuntimeError):
        PIPELINE.analyzer("glf")._an()
    h = client.get("/api/health").json()
    assert h["engines"]["camel-bert-msa"]["available"] is False and h["engines"]["mishkal"]["available"] is True
    assert client.get("/api/words/readings", params={"word": "العلم"}).status_code == 503


def test_msa_uses_mishkal_and_flags_ambiguous_words(low):
    res = PIPELINE.run(SENTENCE, "msa")
    assert res.engine == "mishkal" and res.secondary is None
    alam = res.tokens[2]
    assert alam.status == "ambiguous" and "LOW_MEMORY" in alam.reason
    assert any(c.diac.startswith("الْعَلَم") for c in alam.candidates)
    assert all(c.sources == ["mishkal"] for c in alam.candidates)
    assert res.tokens[3].status == "confident"                                    # في


def test_translation_without_ai_still_gives_local_tashkeel(client, low):
    r = client.post("/api/translate", json={"text": SENTENCE}).json()
    sd = r["source_diacritization"]
    assert r["pipeline_error"] is None and sd["engine"] == "mishkal" and sd["vocalized"]
    assert 2 in sd["ambiguous_tokens"] and r["homographs"] == []
    assert r["detection"]["variety"] == "msa"


def test_claude_resolves_mishkal_ambiguity(client, low, monkeypatch):
    def h(req):
        ch = []
        for t in req["context"]["tokens"]:
            if t["word"] == "العلم":
                c = next(c for c in t["candidates"] if c["diac"].startswith("الْعَلَم"))
                ch.append({"index": t["index"], "candidate_id": c["id"], "confidence": 0.95})
            if t["word"] == "رفع":
                c = next(c for c in t["candidates"] if c["diac"] == "رَفَعَ")
                ch.append({"index": t["index"], "candidate_id": c["id"], "confidence": 0.95})
        return {"translation": "The students raised the flag on National Day.", "detected_variety": "msa",
                "diacritic_choices": ch}
    monkeypatch.setattr(svc, "get_provider", lambda: claude(h))
    r = client.post("/api/translate", json={"text": SENTENCE}).json()
    sd = r["source_diacritization"]
    assert r["ai"]["status"] == "ok" and not r["ai"]["rejected_choices"]
    assert sd["tokens"][2]["source"] == "ai" and sd["tokens"][2]["vocalized"].startswith("الْعَلَم")
    assert sd["vocalized"].startswith("رَفَعَ")


def test_dialect_is_identified_by_claude_and_vocalized_with_checked_letters(client, low, monkeypatch):
    text = "الجو حلو اليوم"                         # no dialect-marker word: only the AI can tell
    monkeypatch.setattr(svc, "get_provider", lambda: claude(lambda req: {
        "translation": "The weather is nice today.", "detected_variety": "glf",
        "source_vocalized": "الجَوّ حِلْو اليُوم"}))
    r = client.post("/api/translate", json={"text": text}).json()
    d = r["detection"]
    assert d["variety"] == "glf" and d["dialect"]["source"] == "ai" and d["dialect"]["low_confidence"] is True
    sd = r["source_diacritization"]
    assert sd["engine"] == "ai-proposed" and sd["vocalized"] == "الجَوّ حِلْو اليُوم"
    assert all(t["source"] == "ai_unverified" for t in sd["tokens"])


def test_dialect_words_are_detected_without_madar(low):
    variety, det, override = svc.identify_variety("وش تبي تسوي", "auto")
    assert variety == "glf" and det["source"] == "markers" and override is None
    assert svc.identify_variety("ازيك يا عم", "egy")[0] == "egy"


def test_ai_vocalization_with_different_letters_is_refused(client, low, monkeypatch):
    monkeypatch.setattr(svc, "get_provider", lambda: claude(lambda req: {
        "translation": "x", "detected_variety": "egy", "source_vocalized": "كلام تاني خالص"}))
    r = client.post("/api/translate", json={"text": "انا عايز اروح"}).json()
    assert r["source_diacritization"]["vocalized"] is None                       # nothing invented


def test_user_selected_egyptian_uses_ai_vocalization(client, low, monkeypatch):
    monkeypatch.setattr(svc, "get_provider", lambda: claude(lambda req: {
        "translation": "I want to go", "detected_variety": "egy", "source_vocalized": "أنا عايِز أرُوح"}))
    r = client.post("/api/translate", json={"text": "أنا عايز أروح", "source_dialect": "egy"}).json()
    assert r["detection"]["user_override"] == "egy"
    assert r["source_diacritization"]["vocalized"] == "أنا عايِز أرُوح"
    assert "LOW_MEMORY" in " ".join(r["source_diacritization"]["notes"])


def test_input_check_does_not_load_morphology_and_still_answers(client, low):
    r = client.post("/api/input/check", json={"text": "ذهبت الى المدرشة صباحا"}).json()
    assert r["local"]["analyzer_available"] is False and r["status"] in ("ok", "uncertain")
    assert r["suggestions"] == []                                              # no AI connected: silent, never blocks


def test_word_details_and_dictionary_work(client, low):
    assert client.post("/api/words/details", json={"word": "العلم"}).status_code == 200
    d = client.get("/api/dictionary", params={"q": "وش"}).json()
    assert d["morphology"] is None and any(e["expression"] == "وش" for e in d["entries"])


def test_process_memory_stays_small():
    """A fresh process in LOW_MEMORY mode serving the main endpoints: no torch, no morphology DB, small RSS."""
    script = textwrap.dedent("""
        import sys, json
        from fastapi.testclient import TestClient
        from app.main import app
        from app.diacritization.analyzer import MorphAnalyzer
        with TestClient(app) as c:
            c.post("/api/translate", json={"text": "رفع الطلاب العلم في اليوم الوطني"})
            c.post("/api/translate", json={"text": "وش تبي تسوي اليوم"})
            c.post("/api/translate", json={"text": "انا عايز اروح", "source_dialect": "egy"})
            c.post("/api/input/check", json={"text": "ذهبت الى المدرشة صباحا"})
            c.post("/api/words/details", json={"word": "العلم"})
            c.get("/api/dictionary", params={"q": "علم"})
            c.get("/api/health")
        rss = int(next(l for l in open("/proc/self/status") if l.startswith("VmHWM")).split()[1]) // 1024
        print(json.dumps({"peak_mb": rss, "torch": "torch" in sys.modules, "morph_dbs": len(MorphAnalyzer._cache),
                          "bert": "camel_tools.disambig.bert" in sys.modules}))
    """)
    env = {**os.environ, "LOW_MEMORY": "true", "PRELOAD_MODELS": "false", "AI_PROVIDER": "none",
           "DATABASE_URL": "sqlite:////tmp/arablingo_lowmem_test.db"}
    out = subprocess.run([sys.executable, "-c", script], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    m = json.loads(out.stdout.strip().splitlines()[-1])
    assert m["torch"] is False and m["bert"] is False and m["morph_dbs"] == 0
    assert m["peak_mb"] < 300, m
    print("low-memory peak RSS:", m)

from pathlib import Path

import httpx

from app.ai.providers.http_provider import HTTPProvider
from app.ai.schemas import LinguisticContext, TranslateRequest

H = {"X-Client-Id": "test-client-123"}
T = {"X-Dashboard-Token": "test-token"}


def test_health(client):
    r = client.get("/api/health").json()
    assert r["ok"] and r["ai"]["mode"] == "demo"
    assert r["engines"]["camel-bert-msa"]["available"]


def test_translate_demo_homograph(client):
    r = client.post("/api/translate", json={"text": "رفع الطلاب العلم في اليوم الوطني", "target_language": "en"}).json()
    assert r["demo"] is True and r["ai"]["status"] == "ok"
    assert "الْعَلَم" in r["source_diacritization"]["vocalized"]
    assert r["id"]


def test_translate_without_fixture_reports_missing_integration(client):
    r = client.post("/api/translate", json={"text": "هذا نص تجريبي", "target_language": "en"}).json()
    assert r["ai"]["status"] == "missing_integration"
    assert r["ai"]["data"] is None
    assert r["source_diacritization"]["vocalized"]          # local analysis still works


def test_validation(client):
    r = client.post("/api/translate", json={"text": "  ", "target_language": "en"})
    assert r.status_code == 422
    r = client.post("/api/corrections", json={"original_expression": "x", "ai_output": "y",
                                               "suggested_correction": "zz", "category": "bogus"})
    assert r.status_code == 422


def test_favorites_persist(client):
    f = client.post("/api/favorites", json={"expression": "وش", "translation": "What?"}, headers=H).json()
    assert client.get("/api/favorites", headers=H).json()[0]["id"] == f["id"]
    assert client.get("/api/favorites", headers={"X-Client-Id": "someone-else-1"}).json() == []
    client.post(f"/api/favorites/{f['id']}/reviewed", headers=H)
    assert client.delete(f"/api/favorites/{f['id']}", headers=H).status_code == 204


def test_dictionary_and_readings(client):
    r = client.get("/api/dictionary", params={"q": "علم"}).json()
    assert any(e["expression"] == "علم" for e in r["entries"])
    assert r["morphology"]["homograph"] is True


def test_correction_workflow(client):
    res = client.post("/api/translate", json={"text": "وش", "target_language": "en"}).json()
    c = client.post("/api/corrections", json={
        "result_id": res["id"], "original_expression": "وش", "ai_output": "What?",
        "suggested_correction": "Add the Hijazi variant إيش", "category": "synonym",
        "corrected_expression": "إيش", "expert_name": "Dr. Test"}).json()
    assert c["status"] == "new"
    assert client.get("/api/dashboard/corrections").status_code == 401
    lst = client.get("/api/dashboard/corrections", headers=T).json()
    assert lst["total"] >= 1
    assert client.patch(f"/api/dashboard/corrections/{c['id']}", json={"status": "approved"}, headers=T).status_code == 422
    d = client.patch(f"/api/dashboard/corrections/{c['id']}", json={"status": "approved", "reviewer": "Lead"}, headers=T).json()
    assert d["status"] == "approved" and len(d["events"]) == 1
    ds = client.get("/api/dashboard/dataset", headers=T).json()
    assert any(x["correction_id"] == c["id"] for x in ds)
    # original result untouched
    assert d["result"]["input"]["text"] == "وش"
    client.patch(f"/api/dashboard/corrections/{c['id']}", json={"status": "rejected", "reviewer": "Lead"}, headers=T)
    assert not any(x["correction_id"] == c["id"] for x in client.get("/api/dashboard/dataset", headers=T).json())


def test_ocr_tesseract(client):
    img = Path(__file__).parent / "fixtures" / "arabic_sample.png"
    r = client.post("/api/ocr", files={"image": ("a.png", img.read_bytes(), "image/png")})
    if r.status_code == 501:   # tesseract not installed on this machine
        return
    assert "طلب العلم فريضة" in r.json()["text"]


def test_asr_and_handwriting_report_missing_integration(client):
    r = client.post("/api/asr", files={"audio": ("a.webm", b"\x1aE\xdf\xa3fake", "audio/webm")})
    assert r.status_code == 501 and r.json()["service"] == "asr"
    r = client.post("/api/handwriting", json={"image_png_base64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="})
    assert r.status_code == 501 and r.json()["service"] == "handwriting"


def test_http_provider_contract():
    """Your AI service only has to accept TranslateRequest and return AITranslation JSON."""
    def handler(request: httpx.Request):
        body = TranslateRequest.model_validate_json(request.content)
        assert request.headers["authorization"] == "Bearer k"
        cand = next(c for t in body.context.tokens for c in t.candidates if c.lemma == "عَلَم")
        return httpx.Response(200, json={"translation": "the flag", "diacritic_choices": [
            {"index": 0, "candidate_id": cand.id, "confidence": 0.9}]})

    from app.diacritization.pipeline import PIPELINE
    from app.services.translate import context_from
    res = PIPELINE.run("العلم", "msa")
    ctx = context_from("arabic", None, None, res)
    p = HTTPProvider("https://ai.example", "k", transport=httpx.MockTransport(handler))
    out = p.translate(TranslateRequest(text="العلم", context=ctx))
    assert out.translation == "the flag"
    PIPELINE.apply_ai(res, out.diacritic_choices)
    assert res.tokens[0].source == "ai"

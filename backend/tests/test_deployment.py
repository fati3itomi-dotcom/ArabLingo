"""Settings used by the public test deployment (no AI, Postgres URL from the host)."""
import pytest

from app.config import Settings, get_settings


@pytest.mark.parametrize("url, expected", [
    ("postgresql://u:p@host.neon.tech/db?sslmode=require", "postgresql+psycopg://u:p@host.neon.tech/db?sslmode=require"),
    ("postgres://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ("postgresql+psycopg://u@h/db", "postgresql+psycopg://u@h/db"),
    ("sqlite:///./arablingo.db", "sqlite:///./arablingo.db"),
])
def test_database_url_from_hosting_providers_is_accepted(url, expected):
    assert Settings(_env_file=None, database_url=url).sqlalchemy_url == expected


@pytest.fixture
def public(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "show_setup_hints", False)
    from app.ai.providers.not_configured import NotConfiguredProvider
    from app.services import input_check, translate
    monkeypatch.setattr(translate, "get_provider", lambda: NotConfiguredProvider())
    monkeypatch.setattr(input_check, "get_provider", lambda: NotConfiguredProvider())
    return s


def test_all_dialects_stay_available_and_setup_hints_are_hidden(client, public):
    m = client.get("/api/meta").json()
    assert {"msa", "egy", "glf", "lev"} <= {d["code"] for d in m["dialects"]}
    r = client.post("/api/translate", json={"text": "رفع الطلاب العلم في اليوم الوطني"}).json()
    assert r["source_diacritization"]["engine"] == "camel-bert-msa"
    assert r["ai"]["status"] == "missing_integration" and r["ai"]["how_to_enable"] == ""
    assert "غير مفعّلة في هذه النسخة التجريبية" in r["ai"]["message"]
    e = client.post("/api/translate", json={"text": "انا عايز اروح البيت", "source_dialect": "egy"}).json()
    assert e["detection"]["variety"] == "egy" and e["source_diacritization"]["engine"] == "camel-bert-egy"


def test_corrections_and_dashboard_work_without_ai(client, public):
    t = client.post("/api/translate", json={"text": "العلم"}).json()
    c = client.post("/api/corrections", headers={"X-Client-Id": "expert-device-01"}, json={
        "result_id": t["id"], "original_expression": "العلم", "ai_output": "(no AI output)",
        "suggested_correction": "القراءة الصحيحة هنا الْعَلَم", "category": "diacritics", "notes": "تعليق الخبير"}).json()
    assert c["status"] == "new"
    got = client.get(f"/api/dashboard/corrections/{c['id']}", headers={"X-Dashboard-Token": "test-token"}).json()
    assert got["notes"] == "تعليق الخبير"

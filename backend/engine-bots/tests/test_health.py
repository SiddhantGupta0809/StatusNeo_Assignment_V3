import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core import embeddings, generation
from tests.conftest import FakePool


def test_health_is_ok_and_never_calls_openai_or_groq(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("/health must not call an LLM provider")

    monkeypatch.setattr(embeddings, "embed_texts", boom)
    monkeypatch.setattr(embeddings, "embed_query", boom)
    monkeypatch.setattr(embeddings, "get_client", boom)
    monkeypatch.setattr(generation, "chat", boom)
    monkeypatch.setattr(generation, "_client", boom)

    with TestClient(create_app(pool=FakePool())) as c:
        res = c.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "db": "ok", "pgvector": "0.8.2", "bots": ["company_hr_policy", "hdfc_bank_policies"],
                          "classifiers": {"adult_gbm": "ok", "adult_logreg": "ok"}}


def test_health_reports_a_missing_database_as_degraded():
    with TestClient(create_app()) as c:  # conftest makes build_pool return None
        res = c.get("/health")
    assert res.status_code == 503
    assert res.json()["db"] == "not configured" and res.json()["status"] == "degraded"
    assert res.json()["bots"] == ["company_hr_policy", "hdfc_bank_policies"]


def test_health_reports_an_unreachable_database():
    class Broken(FakePool):
        def connection(self, timeout=None):
            raise ConnectionError("no route to host")

    with TestClient(create_app(pool=Broken())) as c:
        res = c.get("/health")
    assert res.status_code == 503 and res.json()["db"] == "unreachable"
    assert "no route" not in res.text  # no internals in the response


def test_cors_only_allows_configured_origins():
    with TestClient(create_app(pool=FakePool())) as c:
        ok = c.options("/rag/company_hr_policy/ask", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
        bad = c.options("/rag/company_hr_policy/ask", headers={
            "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers

from fastapi.testclient import TestClient

from app.config import get_settings, to_sqlalchemy_url
from app.db import get_sessionmaker
from app.main import create_app


def test_database_url_is_converted_and_requires_ssl():
    url = to_sqlalchemy_url("postgresql://postgres.abc:p%40ss@aws-0-x.pooler.supabase.com:5432/postgres")
    assert url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in url
    assert "p%40ss" in url  # password survives round-trip
    assert to_sqlalchemy_url("postgres://u:p@h:5432/d").startswith("postgresql+psycopg://")


def test_existing_sslmode_is_kept():
    assert "sslmode=verify-full" in to_sqlalchemy_url("postgresql://u:p@h/d?sslmode=verify-full")


def test_origins_parsed_from_env(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:5173, https://app.vercel.app/")
    get_settings.cache_clear()
    assert get_settings().origins == ["http://localhost:5173", "https://app.vercel.app"]


def test_cors_allows_only_listed_origins(monkeypatch, factory):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.vercel.app")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_sessionmaker] = lambda: factory
    c = TestClient(app)
    ok = c.get("/api/v1/bots", headers={"Origin": "https://app.vercel.app"})
    assert ok.headers.get("access-control-allow-origin") == "https://app.vercel.app"
    bad = c.get("/api/v1/bots", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_unexpected_errors_are_clean_json(factory):
    app = create_app()
    app.dependency_overrides[get_sessionmaker] = lambda: (_ for _ in ()).throw(RuntimeError("boom postgres://u:secret@h/d"))
    r = TestClient(app, raise_server_exceptions=False).get("/api/v1/bots")
    assert r.status_code == 500
    assert r.json() == {"detail": "Internal server error"}

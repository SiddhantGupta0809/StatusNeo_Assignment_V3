from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db import get_sessionmaker
from app.main import create_app
from fastapi.testclient import TestClient


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": "ok", "pgvector": "0.8.0"}


def test_health_degraded_when_pgvector_missing(client, factory):
    with factory() as s:
        s.execute(text("delete from pg_extension"))
        s.commit()
    r = client.get("/health")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "degraded" and body["db"] == "ok"
    assert "not installed" in body["pgvector"]


def test_health_degraded_when_database_down_and_leaks_nothing():
    class Dead:
        def __call__(self):
            raise OperationalError("select 1", {}, Exception("password=hunter2 host=db.secret.example"))

    app = create_app()
    app.dependency_overrides[get_sessionmaker] = lambda: Dead()
    r = TestClient(app).get("/health")
    assert r.status_code == 503
    assert r.json()["status"] == "degraded"
    assert "unreachable" in r.json()["db"]
    assert "hunter2" not in r.text and "secret.example" not in r.text


def test_health_degraded_when_not_configured(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from app import db
    db.get_engine.cache_clear(); db.get_sessionmaker.cache_clear()
    r = TestClient(create_app()).get("/health")
    assert r.status_code == 503
    assert "not configured" in r.json()["db"]

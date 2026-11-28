"""Health check: database reachable + pgvector installed. Never exposes connection details."""
import logging

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

log = logging.getLogger(__name__)


def run_health_checks(factory: sessionmaker[Session] | None) -> tuple[dict[str, str], bool]:
    """Returns (body, healthy). The body keeps the same keys whether healthy or degraded."""
    body = {"status": "ok", "db": "ok", "pgvector": "unknown"}
    if factory is None:
        return {"status": "degraded", "db": "not configured: DATABASE_URL is not set", "pgvector": "unknown"}, False

    try:
        with factory() as session:
            session.execute(text("select 1"))
            try:
                version = session.execute(text("select extversion from pg_extension where extname = 'vector'")).scalar()
            except Exception:  # noqa: BLE001 - reported below, details only go to the log
                log.exception("pgvector check failed")
                body.update(status="degraded", pgvector="check failed")
            else:
                if version is None:
                    body.update(status="degraded", pgvector="not installed: enable the 'vector' extension in Supabase")
                else:
                    body["pgvector"] = str(version)
    except Exception:  # noqa: BLE001
        log.exception("database health check failed")
        return {"status": "degraded", "db": "unreachable: check DATABASE_URL, password and that the project is not paused", "pgvector": "unknown"}, False
    return body, body["status"] == "ok"

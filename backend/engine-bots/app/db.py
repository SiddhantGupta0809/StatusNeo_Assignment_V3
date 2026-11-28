"""One shared, small connection pool for the whole service."""
from __future__ import annotations

import logging

from psycopg_pool import ConnectionPool

from core import store

from app.config import Settings

log = logging.getLogger("engine.db")


def _configure(conn) -> None:
    store.prepare_connection(conn)  # search_path + pgvector type registration
    conn.commit()  # leave the connection idle (no open transaction) before it joins the pool


def build_pool(settings: Settings) -> ConnectionPool | None:
    """None when DATABASE_URL is not set, so the app can still start and /health can say so."""
    if not settings.conninfo:
        return None
    pool = ConnectionPool(
        settings.conninfo,
        min_size=1,
        max_size=5,
        kwargs={"autocommit": True, "prepare_threshold": None},  # safe behind Supabase's pooler
        configure=_configure,
        check=ConnectionPool.check_connection,  # drop connections the server closed
        open=False,
    )
    try:
        pool.open(wait=True, timeout=15)
    except Exception:  # the app still starts; /health reports "unreachable" until the DB is back
        log.exception("Could not open the database pool yet; it will keep retrying in the background")
    return pool


def check_db(pool: ConnectionPool | None) -> tuple[str, str | None]:
    """('ok' | 'not configured' | 'unreachable', pgvector version or None). Never calls OpenAI/Groq."""
    if pool is None:
        return "not configured", None
    try:
        with pool.connection(timeout=5) as conn:
            conn.execute("select 1")
            row = conn.execute("select extversion from pg_extension where extname = 'vector'").fetchone()
        return "ok", row[0] if row else None
    except Exception:
        log.exception("Database health check failed")
        return "unreachable", None

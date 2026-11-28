"""
One engine + connection pool for the whole service.

Every endpoint (bots now, RAG/test-sets/runs later) must get its sessions from here,
so we never open a second pool against the same Supabase database.
"""
import logging
from collections.abc import Iterator
from functools import lru_cache

from fastapi import Depends, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def get_engine() -> Engine | None:
    """Create the pooled engine on first use. Returns None when DATABASE_URL is not set."""
    url = get_settings().sqlalchemy_url
    if url is None:
        return None
    # Small pool (5) suits the Supabase free tier. pre_ping drops dead pooled connections.
    return create_engine(url, pool_size=5, max_overflow=0, pool_pre_ping=True, pool_recycle=1800)


@lru_cache
def get_sessionmaker() -> sessionmaker[Session] | None:
    engine = get_engine()
    return sessionmaker(bind=engine, expire_on_commit=False) if engine else None


def get_session(factory: sessionmaker[Session] | None = Depends(get_sessionmaker)) -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    if factory is None:
        log.error("DATABASE_URL is not configured")
        raise HTTPException(status_code=503, detail="Database is not configured")
    with factory() as session:
        yield session

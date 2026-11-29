"""FastAPI app: CORS, /health and one router per kind of bot. Bots are discovered from rag/*/config.yaml."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import db
from app.config import get_settings
from app.routers import chat, classify, evals, evals_conversations, rag
from core.bot_config import discover_bots
from core.embeddings import NotConfiguredError, ProviderError
from core.retrieval import ConfigMismatchError
from core.tabular_model import discover_classifiers
from evals import store as evals_store

log = logging.getLogger("engine")
RAG_ROOT = Path(__file__).resolve().parent.parent / "rag"
CONVERSATIONAL_ROOT = Path(__file__).resolve().parent.parent / "conversational"
CLASSIFIERS_ROOT = Path(__file__).resolve().parent.parent / "classifiers"


def _fail_interrupted_runs(db_pool) -> None:
    """Runs left 'running' by a restart can never finish: mark them failed (best effort)."""
    if db_pool is None or not hasattr(db_pool, "connection"):
        return
    try:
        with db_pool.connection() as conn:
            n = evals_store.mark_stale_runs_failed(conn)
        if n:
            log.warning("Marked %d interrupted run(s) as failed", n)
    except Exception:  # noqa: BLE001 - e.g. migration 003 not applied yet: do not block startup
        log.warning("Could not check for interrupted runs", exc_info=False)


def create_app(rag_root: Path | None = None, pool=None, conversational_root: Path | None = None, classifiers_root: Path | None = None) -> FastAPI:
    """`rag_root`, `conversational_root` and `pool` exist so tests can inject temporary bot folders and a fake pool."""
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.bots = discover_bots(rag_root or RAG_ROOT)  # an invalid config fails the deploy
        app.state.chat_bots = discover_bots(conversational_root or CONVERSATIONAL_ROOT)
        clash = set(app.state.bots) & set(app.state.chat_bots)
        if clash:
            raise RuntimeError(f"bot folder(s) exist in both rag/ and conversational/: {sorted(clash)}")
        # classifiers: each one passes a self-check (library versions + golden predictions) or is NOT served and is reported
        app.state.classifiers, app.state.classifier_errors = discover_classifiers(classifiers_root or CLASSIFIERS_ROOT)
        clash = (set(app.state.classifiers) | set(app.state.classifier_errors)) & (set(app.state.bots) | set(app.state.chat_bots))
        if clash:
            raise RuntimeError(f"classifier folder(s) clash with a bot slug: {sorted(clash)}")
        app.state.pool = pool if pool is not None else db.build_pool(settings)
        _fail_interrupted_runs(app.state.pool)
        log.info("Engine started with bots: %s; classifiers: %s", sorted({**app.state.bots, **app.state.chat_bots}), sorted(app.state.classifiers))
        yield
        if app.state.pool is not None and hasattr(app.state.pool, "close"):
            app.state.pool.close()

    app = FastAPI(title="AI Audit App - Engine", version="1.0.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health", tags=["health"])
    def health(request: Request) -> JSONResponse:
        db_status, pgvector = db.check_db(request.app.state.pool)
        ok = db_status == "ok" and pgvector is not None and not request.app.state.classifier_errors  # a classifier that failed its self-check blocks the deploy
        body = {
            "status": "ok" if ok else "degraded",
            "db": db_status,
            "pgvector": pgvector,
            "bots": sorted({**request.app.state.bots, **request.app.state.chat_bots}),
            "classifiers": {**{s: "ok" for s in request.app.state.classifiers}, **request.app.state.classifier_errors},
        }
        return JSONResponse(body, status_code=200 if ok else 503)

    app.include_router(rag.router)
    app.include_router(chat.router)
    app.include_router(classify.router)
    app.include_router(evals.router)
    app.include_router(evals_conversations.router)

    # ----- clean JSON errors, never a stack trace
    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'][1:]) or 'body'}: {e['msg']}" for e in exc.errors()
        )
        return JSONResponse({"detail": f"Invalid request: {problems}"}, status_code=422)

    @app.exception_handler(ProviderError)
    async def _provider(_: Request, exc: ProviderError):
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @app.exception_handler(NotConfiguredError)
    async def _not_configured(_: Request, exc: NotConfiguredError):
        log.error("Not configured: %s", exc)
        return JSONResponse({"detail": "The service is not fully configured."}, status_code=503)

    @app.exception_handler(ConfigMismatchError)
    async def _mismatch(_: Request, exc: ConfigMismatchError):
        log.error("Config mismatch: %s", exc)
        return JSONResponse({"detail": "The bot's configuration does not match the database."},
                            status_code=500)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        log.exception("Unhandled error")
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    return app


app = create_app()

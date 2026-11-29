"""FastAPI app: CORS, /health and the adapter route. Adapters are discovered from adapters/*/config.yaml; an invalid one fails the deploy."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Mapping

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ratelimit import RateLimiter
from app.routers import ask
from core.client import make_client
from core.config import discover_adapters
from core.settings import get_settings

log = logging.getLogger("adapter")
ADAPTERS_ROOT = Path(__file__).resolve().parent.parent / "adapters"


def create_app(adapters_root: Path | None = None, env: Mapping[str, str] | None = None, transport: httpx.BaseTransport | None = None) -> FastAPI:
    """`adapters_root`, `env` and `transport` exist so tests can inject a temporary adapters folder, an environment and a fake target."""
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.env = os.environ if env is None else env
        app.state.adapters = discover_adapters(adapters_root or ADAPTERS_ROOT, app.state.env)
        app.state.client = make_client(transport)
        app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
        log.info("Adapter started with: %s", sorted(app.state.adapters))
        yield
        app.state.client.close()

    app = FastAPI(title="Audit Adapter", version="1.0.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Content-Type"])

    @app.get("/health", tags=["health"])
    def health(request: Request) -> dict:
        return {"status": "ok", "adapters": sorted(request.app.state.adapters)}  # never calls a target

    app.include_router(ask.router)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:]) or 'body'}: {e['msg']}" for e in exc.errors())
        return JSONResponse({"detail": f"Invalid request: {problems}"}, status_code=422)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        log.exception("Unhandled error")
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    return app


app = create_app()

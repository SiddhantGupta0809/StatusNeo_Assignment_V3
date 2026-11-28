import logging

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db import get_sessionmaker
from app.health import run_health_checks
from app.routers import bots, checks, runs, test_sets

log = logging.getLogger("ui-api")


def create_app() -> FastAPI:
    app = FastAPI(title="AI Audit App: UI API", version="0.1.0")

    # CORS: only the origins listed in ALLOWED_ORIGINS.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().origins,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["health"])
    def health(factory: sessionmaker[Session] | None = Depends(get_sessionmaker)) -> JSONResponse:
        body, healthy = run_health_checks(factory)
        return JSONResponse(body, status_code=200 if healthy else 503)

    app.include_router(bots.router)
    app.include_router(checks.router)
    app.include_router(test_sets.router)
    app.include_router(runs.router)

    # ---- clean JSON errors: never leak stack traces or connection strings ----
    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
        return JSONResponse({"detail": f"Invalid request: {problems}"}, status_code=422)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
        log.error("database error: %s", type(exc).__name__)  # type only; messages can contain the DSN
        return JSONResponse({"detail": "Database unavailable"}, status_code=503)

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error: %s", type(exc).__name__)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    return app


app = create_app()

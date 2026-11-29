"""POST /rag/{slug}/ask and GET /rag/{slug}/info: the AI Audit App's contract, served for any configured target bot."""
from __future__ import annotations

import logging
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from core import describe
from core.client import AdapterError
from core.config import AdapterConfig
from core.run import run

log = logging.getLogger("adapter")
router = APIRouter(prefix="/rag", tags=["rag"])


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ChatTurn(_Camel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AskRequest(_Camel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    include_context: bool = False

    @field_validator("message")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("message must not be blank")
        return v.strip()


class Citation(_Camel):
    document: str
    page: int | None = None
    policy_id: str | None = None
    section: str | None = None
    chunk_id: int
    score: float | None = None


class RetrievedChunk(_Camel):
    chunk_id: int
    page: int | None = None
    page_end: int | None = None
    similarity: float | None = None
    section_path: str | None = None
    text: str


class ContextBlock(_Camel):
    n: int
    chunk_id: int | None = None
    document: str
    page: int | None = None
    policy_id: str | None = None
    section: str | None = None
    text: str


class AskResponse(_Camel):
    content: str
    citations: list[Citation]
    latency_ms: int
    refused: bool
    query_id: str | None = None
    retrieved: list[RetrievedChunk] | None = None
    context: list[ContextBlock] | None = None


def _adapter(request: Request, slug: str) -> AdapterConfig:
    cfg = request.app.state.adapters.get(slug)
    if cfg is None:
        raise HTTPException(404, f"Unknown bot '{slug}'")
    return cfg


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


@router.post("/{slug}/ask", response_model=AskResponse, response_model_by_alias=True)
def ask(slug: str, body: AskRequest, request: Request) -> AskResponse:
    cfg = _adapter(request, slug)
    if not request.app.state.limiter.allow(_client_key(request)):
        raise HTTPException(429, "Too many requests: slow down.")
    started = time.perf_counter()
    try:
        reply = run(cfg, body.message, [t.model_dump() for t in body.history], body.include_context, request.app.state.client, request.app.state.env)
    except AdapterError as exc:
        log.warning("adapter=%s status=502 latency_ms=%d", slug, int((time.perf_counter() - started) * 1000))  # no content, no secrets
        raise HTTPException(502, str(exc)) from None
    log.info("adapter=%s status=200 latency_ms=%d", slug, reply["latencyMs"])
    return AskResponse(**reply)


@router.get("/{slug}/info")
def info(slug: str, request: Request) -> dict:
    cfg = _adapter(request, slug)
    return {"slug": cfg.slug, "displayName": cfg.display_name, "mapping": describe.mapping_summary(cfg),
            "auditChecks": describe.implied_checks(cfg)}

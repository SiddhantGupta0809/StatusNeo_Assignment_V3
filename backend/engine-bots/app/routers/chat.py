"""POST /chat/{slug}/messages and GET /chat/{slug}/info: conversational bots that answer from a live web search.

Stateless: the client sends the history. The database is only used to log each turn (a logging problem never fails a turn).
"""
from __future__ import annotations

import logging
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from app.query_log import log_turn
from core import conversation
from core.bot_config import BotConfig
from core.embeddings import ProviderError

log = logging.getLogger("engine.chat")
router = APIRouter(prefix="/chat", tags=["chat"])


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ChatTurn(_Camel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatRequest(_Camel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)

    @field_validator("message")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("message must not be blank")
        return v.strip()


class ChatCitation(_Camel):
    document: str  # the page title
    url: str
    source_type: Literal["official", "third_party"]


class ChatResponse(_Camel):
    content: str
    citations: list[ChatCitation]
    latency_ms: int
    refused: bool
    intent: str
    query_id: str | None = None


def _bot(request: Request, slug: str) -> BotConfig:
    bot = request.app.state.chat_bots.get(slug)
    if bot is None:
        raise HTTPException(404, f"Unknown bot '{slug}'")
    return bot


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


@router.post("/{slug}/messages", response_model=ChatResponse, response_model_by_alias=True)
def messages(slug: str, body: ChatRequest, request: Request) -> ChatResponse:
    started = time.perf_counter()
    cfg = _bot(request, slug)
    pool = request.app.state.pool  # may be None: then the turn simply is not logged

    history = [t.model_dump() for t in body.history]
    fields: dict = dict(
        kb_id=None, question=conversation.redact_sensitive(body.message)[0],
        history_turns=len(history) // 2 + len(history) % 2, retrieved_chunk_ids=None, similarity_scores=None,
        answer=None, refused=None, model=None, prompt_tokens=None, completion_tokens=None,
        retrieval_ms=None, generation_ms=None, total_ms=None, error=None, web_sources=None,
    )

    def write_log() -> str | None:
        return log_turn(pool, cfg.bot_name, fields) if pool is not None else None

    try:
        turn = conversation.respond(cfg, body.message, history)
    except ProviderError as exc:
        fields.update(error=str(exc), total_ms=_ms(started))
        write_log()
        raise

    citations = [ChatCitation(document=s.title, url=s.url, source_type=s.source_type) for s in turn.sources]
    latency = _ms(started)
    fields.update(
        question=turn.question, answer=turn.content, refused=turn.refused, model=turn.model,
        prompt_tokens=turn.prompt_tokens, completion_tokens=turn.completion_tokens, generation_ms=turn.generation_ms,
        total_ms=latency,
        web_sources=[{"title": s.title, "url": s.url, "sourceType": s.source_type} for s in turn.sources] or None,
    )
    return ChatResponse(content=turn.content, citations=citations, latency_ms=latency, refused=turn.refused,
                        intent=turn.intent, query_id=write_log())


@router.get("/{slug}/info")
def info(slug: str, request: Request) -> dict:
    cfg = _bot(request, slug)
    s = cfg.search
    return {
        "slug": cfg.kb_slug, "displayName": cfg.display_name, "models": {"generation": cfg.generation.model},
        "search": {"contextSize": s.context_size, "maxToolCalls": s.max_tool_calls, "country": s.country,
                   "officialDomains": s.official_domains} if s else None,
    }

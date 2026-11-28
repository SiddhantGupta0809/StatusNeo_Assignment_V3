"""POST /rag/{kb_slug}/ask and GET /rag/{kb_slug}/info: the same code serves every RAG bot."""
from __future__ import annotations

import logging
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from core import embeddings, generation, retrieval, store
from core.bot_config import BotConfig
from core.embeddings import ProviderError

log = logging.getLogger("engine.rag")
router = APIRouter(prefix="/rag", tags=["rag"])


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ChatTurn(_Camel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AskRequest(_Camel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    # Used by the Test Arena: also return what was retrieved and the exact context the model saw.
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
    score: float


class RetrievedChunk(_Camel):
    chunk_id: int
    page: int | None = None
    page_end: int | None = None
    similarity: float
    section_path: str | None = None
    text: str = ""  # the chunk text, so a test run can compare it with the expected passage


class ContextBlockOut(_Camel):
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
    # only when the request sets includeContext
    retrieved: list[RetrievedChunk] | None = None
    context: list[ContextBlockOut] | None = None


def _bot(request: Request, kb_slug: str) -> BotConfig:
    bot = request.app.state.bots.get(kb_slug)
    if bot is None:
        raise HTTPException(404, f"Unknown bot '{kb_slug}'")
    return bot


def _pool(request: Request):
    pool = request.app.state.pool
    if pool is None:
        raise HTTPException(503, "Database is not configured")
    return pool


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


@router.post("/{kb_slug}/ask", response_model=AskResponse, response_model_by_alias=True)
def ask(kb_slug: str, body: AskRequest, request: Request) -> AskResponse:
    started = time.perf_counter()
    cfg = _bot(request, kb_slug)
    pool = _pool(request)

    with pool.connection() as conn:
        kb = store.get_kb(conn, kb_slug)
    if kb is None or not kb.is_active:
        raise HTTPException(404, f"Knowledge base '{kb_slug}' not found")
    retrieval.ensure_kb_matches_config(kb, cfg)

    history = [t.model_dump() for t in body.history]
    log_fields: dict = dict(
        kb_id=kb.kb_id, question=body.message, history_turns=len(history) // 2 + len(history) % 2,
        retrieved_chunk_ids=None, similarity_scores=None, answer=None, refused=None,
        model=cfg.generation.model, prompt_tokens=None, completion_tokens=None,
        retrieval_ms=None, generation_ms=None, total_ms=None, error=None,
    )
    try:
        # 1. follow-up questions become standalone questions
        question = generation.rewrite_question(cfg, body.message, history)

        # 2. embed + hybrid search, always inside this one knowledge base
        t0 = time.perf_counter()
        vector = embeddings.embed_query(question, kb.embedding_model)
        with pool.connection() as conn:
            found = retrieval.retrieve(conn, kb, cfg, question, vector)
        log_fields.update(
            retrieval_ms=_ms(t0), retrieved_chunk_ids=found.candidate_chunk_ids,
            similarity_scores=found.candidate_scores,
        )

        # 3. refuse (no LLM call) or answer from the context
        if found.refused or not found.blocks:
            answer, refused, citations = cfg.refusal_message, True, []
            log_fields.update(generation_ms=0, model=None)
        else:
            t1 = time.perf_counter()
            result = generation.chat(
                generation.build_messages(cfg, question, found.blocks),
                model=cfg.generation.model, temperature=cfg.generation.temperature,
                max_tokens=cfg.generation.max_tokens, provider=cfg.generation.provider,
            )
            answer = result.text
            refused = generation.is_refusal(answer, cfg)
            used = [] if refused else generation.cited_blocks(answer, found.blocks)
            citations = [
                Citation(
                    document=cfg.document_file or cfg.document_title, page=b.page,
                    policy_id=b.policy_id, section=b.section_path, chunk_id=b.chunk_id,
                    score=round(b.similarity, 4),
                )
                for b in used
            ]
            log_fields.update(generation_ms=_ms(t1), prompt_tokens=result.prompt_tokens,
                              completion_tokens=result.completion_tokens)
        log_fields.update(answer=answer, refused=refused)
    except ProviderError as exc:
        log_fields.update(error=str(exc), total_ms=_ms(started))
        _log_query(pool, cfg, log_fields)
        raise

    latency = _ms(started)
    log_fields["total_ms"] = latency
    query_id = _log_query(pool, cfg, log_fields)
    reply = AskResponse(content=answer, citations=citations, latency_ms=latency,
                        refused=refused, query_id=query_id)
    if body.include_context:
        doc = cfg.document_file or cfg.document_title
        reply.retrieved = [
            RetrievedChunk(chunk_id=h.chunk_id, page=h.page_start, page_end=h.page_end,
                           similarity=round(h.similarity, 4), section_path=h.section_path, text=h.content)
            for h in found.candidates
        ]
        reply.context = [
            ContextBlockOut(n=b.n, chunk_id=b.chunk_id, document=doc, page=b.page, policy_id=b.policy_id,
                            section=b.section_path, text=b.text)
            for b in found.blocks
        ]
    return reply


def _log_query(pool, cfg: BotConfig, fields: dict) -> str | None:
    """Write the query_logs row. A logging failure must never fail the request."""
    try:
        with pool.connection() as conn:
            fields["bot_id"] = store.get_bot_id(conn, fields["kb_id"], cfg.bot_name)
            return store.log_query(conn, **fields)
    except Exception:
        log.exception("Could not write query_logs row")
        return None


@router.get("/{kb_slug}/info")
def info(kb_slug: str, request: Request) -> dict:
    cfg = _bot(request, kb_slug)
    pool = _pool(request)
    with pool.connection() as conn:
        kb = store.get_kb(conn, kb_slug)
        if kb is None:
            raise HTTPException(404, f"Knowledge base '{kb_slug}' not found")
        stats = store.kb_stats(conn, kb.kb_id)
    doc, run = stats["document"], stats["lastIngestion"]
    return {
        "kbSlug": cfg.kb_slug,
        "displayName": cfg.display_name,
        "models": {"embedding": kb.embedding_model, "generation": cfg.generation.model},
        "knowledgeBase": {
            "name": kb.name,
            "document": doc["title"] if doc else None,
            "documentVersion": doc["version"] if doc else None,
            "pageCount": doc["page_count"] if doc else None,
            "chunkCount": doc["chunks"] if doc else 0,
            "lastIngestion": (
                {"status": run["status"], "finishedAt": run["finished_at"].isoformat() if run["finished_at"] else None}
                if run else None
            ),
        },
    }

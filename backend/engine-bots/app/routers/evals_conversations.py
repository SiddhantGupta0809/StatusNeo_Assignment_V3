"""POST /evals/test-sets/{id}/generate-conversations: LLM-written conversational test cases from PASTED text."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from app.config import get_settings
from evals import generate_conversations as gen
from evals import services, store

router = APIRouter(prefix="/evals", tags=["evals"])


class GenerateConversationsRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
    context: str = Field(max_length=gen.MAX_CONTEXT_CHARS)
    count: int = Field(default=10, ge=1, le=gen.MAX_CASES)
    max_turns: int = Field(default=3, ge=1, le=gen.MAX_TURNS)
    include_refusals: bool = True

    @field_validator("context")
    @classmethod
    def _long_enough(cls, v: str) -> str:
        v = v.strip()
        if len(v) < gen.MIN_CONTEXT_CHARS:
            raise ValueError(f"paste at least {gen.MIN_CONTEXT_CHARS} characters of policy text")
        return v


@router.post("/test-sets/{test_set_id}/generate-conversations")
def generate_conversations(test_set_id: str, body: GenerateConversationsRequest, request: Request) -> dict:
    try:
        set_uuid = uuid.UUID(test_set_id)
    except ValueError:
        raise HTTPException(404, "Test set not found") from None
    settings = get_settings()
    if not settings.openai_api_key:
        raise HTTPException(503, "OPENAI_API_KEY is not set on the Engine.")
    pool = request.app.state.pool
    if pool is None:
        raise HTTPException(503, "Database is not configured")

    with pool.connection() as conn:
        ts = store.get_test_set(conn, set_uuid)
    if ts is None:
        raise HTTPException(404, "Test set not found")
    if ts["status"] != "draft":
        raise HTTPException(409, "Cases can only be generated into a draft test set.")
    if ts["bot_type"] != "conversational":
        raise HTTPException(400, "This endpoint is for conversational test sets only.")

    generated = gen.generate_conversations(body.context, body.count, body.max_turns, body.include_refusals,
                                           services.make_generator_llm(settings))
    with pool.connection() as conn:
        store.append_generated_cases(conn, set_uuid, generated.cases, f"Pasted text ({len(body.context)} characters)")
    return {"added": len(generated.cases), "singleTurn": generated.single_turn, "multiTurn": generated.multi_turn,
            "refusals": generated.refusals}

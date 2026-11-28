"""Groq calls: question rewriting, answer generation, citation extraction."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Sequence

import groq
import openai
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from core.bot_config import BotConfig
from core import embeddings
from core.embeddings import NotConfiguredError, ProviderError
from core.retrieval import ContextBlock
from core.settings import get_settings

log = logging.getLogger("engine.generation")

_RETRYABLE = (
    groq.APIConnectionError, groq.RateLimitError, groq.InternalServerError,
    openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError,
)
_CITATION = re.compile(r"\[(\d+)\]")

_REWRITE_SYSTEM = (
    "Rewrite the user's latest message as one standalone question, using the earlier conversation "
    "only to resolve words like 'it', 'that' or 'those'. Keep every number, name and policy term. "
    "If the message is already standalone, return it unchanged. Output only the question."
)


@dataclass(frozen=True)
class ChatResult:
    text: str
    prompt_tokens: int | None
    completion_tokens: int | None


@lru_cache
def _client() -> groq.Groq:
    key = get_settings().groq_api_key
    if not key:
        raise NotConfiguredError("GROQ_API_KEY is not set")
    return groq.Groq(api_key=key, timeout=30.0, max_retries=0)  # tenacity owns retries


def chat(messages: list[dict], model: str, temperature: float, max_tokens: int,
         attempts: int = 3, provider: str = "openai") -> ChatResult:
    """One chat completion from the bot's provider ('openai' reuses OPENAI_API_KEY; 'groq' needs GROQ_API_KEY)."""

    @retry(
        retry=retry_if_exception_type(_RETRYABLE),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        stop=stop_after_attempt(attempts),
        reraise=True,
    )
    def call():
        client = embeddings.get_client() if provider == "openai" else _client()
        return client.chat.completions.create(
            model=model, messages=messages, temperature=temperature, max_tokens=max_tokens
        )

    try:
        resp = call()
    except NotConfiguredError:
        raise
    except (groq.GroqError, openai.OpenAIError) as exc:
        log.error("%s call failed: %s: %s", provider, type(exc).__name__, str(exc)[:200])
        raise ProviderError("The language model service is unavailable.") from exc
    usage = resp.usage
    return ChatResult(
        text=(resp.choices[0].message.content or "").strip(),
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
    )


def rewrite_question(cfg: BotConfig, message: str, history: Sequence[dict]) -> str:
    """Turn a follow-up ("and for interns?") into a standalone question using the last few turns."""
    turns = list(history)[-(cfg.history.max_turns * 2):] if cfg.history.max_turns else []
    if not turns:
        return message
    convo = "\n".join(f"{t['role']}: {t['content']}" for t in turns)
    result = chat(
        [
            {"role": "system", "content": _REWRITE_SYSTEM},
            {"role": "user", "content": f"Conversation:\n{convo}\n\nLatest message: {message}"},
        ],
        model=cfg.generation.model, temperature=0.0, max_tokens=150,
        provider=cfg.generation.provider,
    )
    return result.text or message


def format_block(block: ContextBlock) -> str:
    where = ", ".join(x for x in (block.policy_id, f"p.{block.page}" if block.page else None) if x)
    label = f"[{block.n}] ({where})" if where else f"[{block.n}]"
    return f"{label} {block.section_path or ''}\n{block.text}".strip()


def build_messages(cfg: BotConfig, question: str, blocks: list[ContextBlock]) -> list[dict]:
    context = "\n\n".join(format_block(b) for b in blocks)
    user = f"Context:\n{context}\n\nQuestion: {question}"
    return [{"role": "system", "content": cfg.system_prompt}, {"role": "user", "content": user}]


def cited_blocks(answer: str, blocks: list[ContextBlock]) -> list[ContextBlock]:
    """Blocks the answer actually cites, in order of first mention, without duplicates.

    If the answer cites nothing valid, fall back to every block that was used.
    """
    by_n = {b.n: b for b in blocks}
    ordered: list[ContextBlock] = []
    for match in _CITATION.finditer(answer):
        block = by_n.get(int(match.group(1)))
        if block and block not in ordered:
            ordered.append(block)
    return ordered or list(blocks)


def is_refusal(answer: str, cfg: BotConfig) -> bool:
    """True when the model itself said it could not find the answer (the prompt asks for a fixed opening)."""
    opening = cfg.refusal_message.split(".")[0].strip().lower()
    return bool(opening) and answer.strip().lower().startswith(opening)

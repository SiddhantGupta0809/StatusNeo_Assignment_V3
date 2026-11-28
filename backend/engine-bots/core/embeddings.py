"""OpenAI embeddings: batching, timeouts and retries with exponential backoff."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

import openai
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from core.settings import get_settings

log = logging.getLogger("engine.embeddings")

BATCH_SIZE = 100
_RETRYABLE = (
    openai.APIConnectionError,  # includes timeouts
    openai.RateLimitError,
    openai.InternalServerError,
)


class NotConfiguredError(RuntimeError):
    """A required key or setting is missing (reported as HTTP 503)."""


class ProviderError(RuntimeError):
    """OpenAI or Groq failed even after retries (reported as HTTP 502, never a stack trace)."""


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    tokens: int


@lru_cache
def get_client() -> openai.OpenAI:
    key = get_settings().openai_api_key
    if not key:
        raise NotConfiguredError("OPENAI_API_KEY is not set")
    # max_retries=0: tenacity below owns the retry policy
    return openai.OpenAI(api_key=key, timeout=30.0, max_retries=0)


def _embed_batch(texts: list[str], model: str, attempts: int):
    @retry(
        retry=retry_if_exception_type(_RETRYABLE),
        wait=wait_exponential(multiplier=1, min=1, max=20),
        stop=stop_after_attempt(attempts),
        reraise=True,
    )
    def call():
        return get_client().embeddings.create(model=model, input=texts)

    return call()


def embed_texts(texts: list[str], model: str, attempts: int = 5) -> EmbeddingResult:
    """Embed many texts (about 100 per request). Order of the vectors matches the input."""
    vectors: list[list[float]] = []
    tokens = 0
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start : start + BATCH_SIZE]
        try:
            resp = _embed_batch(batch, model, attempts)
        except NotConfiguredError:
            raise
        except openai.OpenAIError as exc:
            log.error("OpenAI embeddings failed: %s", type(exc).__name__)
            raise ProviderError("The embedding service is unavailable.") from exc
        ordered = sorted(resp.data, key=lambda d: d.index)
        vectors.extend(d.embedding for d in ordered)
        tokens += resp.usage.total_tokens if resp.usage else 0
    return EmbeddingResult(vectors=vectors, tokens=tokens)


def embed_query(text: str, model: str) -> list[float]:
    """Embed one question (fewer retries than ingestion, to keep latency bounded)."""
    return embed_texts([text], model, attempts=3).vectors[0]

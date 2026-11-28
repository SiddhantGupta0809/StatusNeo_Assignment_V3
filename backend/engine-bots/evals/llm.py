"""OpenAI chat helper for the judge and the test-case generator (JSON answers, retries, model quirks)."""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache

import openai
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from core.embeddings import NotConfiguredError, ProviderError
from core.settings import get_settings

log = logging.getLogger("engine.evals.llm")
_RETRYABLE = (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError)
_UNSUPPORTED = re.compile(r"(temperature|max_tokens|max_completion_tokens|response_format)", re.I)


@lru_cache
def _client() -> openai.OpenAI:
    key = get_settings().openai_api_key
    if not key:
        raise NotConfiguredError("OPENAI_API_KEY is not set")
    # Reasoning-style models can be slow: allow 120 s per call. tenacity owns the retries.
    return openai.OpenAI(api_key=key, timeout=120.0, max_retries=0)


def chat_json(model: str, system: str, user: str, *, max_tokens: int = 2000, attempts: int = 3) -> dict:
    """One chat call that must return a JSON object. Parameters a model rejects are dropped and retried."""
    params: dict = {"temperature": 0, "max_completion_tokens": max_tokens, "response_format": {"type": "json_object"}}

    @retry(retry=retry_if_exception_type(_RETRYABLE), wait=wait_exponential(multiplier=1, min=1, max=15),
           stop=stop_after_attempt(attempts), reraise=True)
    def call():
        return _client().chat.completions.create(
            model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], **params
        )

    for _ in range(4):  # at most one retry per droppable parameter
        try:
            resp = call()
            break
        except NotConfiguredError:
            raise
        except openai.BadRequestError as exc:
            hit = _UNSUPPORTED.search(str(exc))
            if hit and hit.group(1).lower() in params:
                log.warning("Model %s rejected '%s'; retrying without it", model, hit.group(1))
                params.pop(hit.group(1).lower())
                continue
            raise ProviderError("The judge/generator model rejected the request.") from exc
        except openai.OpenAIError as exc:
            log.error("OpenAI call failed: %s: %s", type(exc).__name__, str(exc)[:200])
            raise ProviderError("The language model service is unavailable.") from exc
    else:
        raise ProviderError("The judge/generator model rejected the request.")

    text = (resp.choices[0].message.content or "").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)  # tolerate prose or code fences around the JSON
        try:
            data = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            data = None
    if not isinstance(data, dict):
        raise ProviderError("The model did not return valid JSON.")
    return data

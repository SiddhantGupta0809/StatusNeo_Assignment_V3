"""Answer a question from a live web search with OpenAI's built-in `web_search` tool (Responses API).

This module only talks to OpenAI and parses the reply; it knows nothing about FastAPI or any particular bot.
Sources come from the reply's `url_citation` annotations. An answer with NO source is never trusted by the caller.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import openai
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from core.bot_config import BotConfig
from core.embeddings import NotConfiguredError, ProviderError
from core.settings import get_settings

log = logging.getLogger("engine.web_search")
_RETRYABLE = (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError)
_TIMEOUT_S = 90.0  # a search can take a while


@dataclass(frozen=True)
class WebSource:
    title: str
    url: str
    source_type: str  # "official" | "third_party"


@dataclass
class WebAnswer:
    text: str  # the answer with inline citations turned into [n]
    sources: list[WebSource] = field(default_factory=list)
    searches: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@lru_cache
def _client() -> openai.OpenAI:
    key = get_settings().openai_api_key
    if not key:
        raise NotConfiguredError("OPENAI_API_KEY is not set")
    return openai.OpenAI(api_key=key, timeout=_TIMEOUT_S, max_retries=0)  # tenacity owns the retries


def clean_url(url: str) -> str:
    """Drop tracking parameters (utm_*), keep everything else."""
    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith("utm_")])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def source_type(url: str, official_domains: list[str]) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return "official" if any(host == d or host.endswith("." + d) for d in (d.lower() for d in official_domains)) else "third_party"


def _annotations(resp) -> tuple[str, list]:
    """(the answer text, its url_citation annotations in text order)."""
    text, notes = "", []
    for item in getattr(resp, "output", None) or []:
        if getattr(item, "type", None) != "message":
            continue
        for part in getattr(item, "content", None) or []:
            if getattr(part, "type", None) == "output_text":
                base = len(text)
                text += part.text
                notes += [(base + n.start_index, base + n.end_index, n) for n in (getattr(part, "annotations", None) or [])
                          if getattr(n, "type", None) == "url_citation"]
    return text, sorted(notes, key=lambda t: t[0])


def parse_response(resp, official_domains: list[str]) -> WebAnswer:
    """Number the sources in order of first mention and replace each inline citation link with its [n]."""
    text, notes = _annotations(resp)
    sources: list[WebSource] = []
    number: dict[str, int] = {}
    for _, _, n in notes:
        url = clean_url(n.url)
        if url not in number:
            sources.append(WebSource(title=(n.title or urlsplit(url).hostname or url).strip(), url=url,
                                     source_type=source_type(url, official_domains)))
            number[url] = len(sources)

    for start, end, n in reversed(notes):  # right to left so earlier indexes stay valid
        if 0 <= start < end <= len(text) and "](" in text[start:end]:  # only replace a real inline link
            text = f"{text[:start].rstrip()} [{number[clean_url(n.url)]}]{text[end:]}"
    text = re.sub(r"(\[\d+\])(?:\s*\1)+", r"\1", text)  # "[1] [1]" -> "[1]"
    text = re.sub(r"[ \t]{2,}", " ", text).replace(" .", ".").replace(" ,", ",").strip()

    usage = getattr(resp, "usage", None)
    searches = sum(1 for i in getattr(resp, "output", None) or [] if getattr(i, "type", None) == "web_search_call")
    return WebAnswer(text=text, sources=sources, searches=searches,
                     prompt_tokens=getattr(usage, "input_tokens", None), completion_tokens=getattr(usage, "output_tokens", None))


def search_answer(cfg: BotConfig, history: list[dict], question: str) -> WebAnswer:
    """One Responses API call with the web_search tool. Failures become ProviderError (a clean 502)."""
    assert cfg.search is not None, "search_answer() needs a web-search bot config"
    s = cfg.search
    tool = {"type": "web_search", "search_context_size": s.context_size,
            "user_location": {"type": "approximate", "country": s.country}}
    messages = [*({"role": t["role"], "content": t["content"]} for t in history[-(cfg.history.max_turns * 2):]),
                {"role": "user", "content": question}]

    @retry(retry=retry_if_exception_type(_RETRYABLE), wait=wait_exponential(multiplier=1, min=1, max=10),
           stop=stop_after_attempt(2), reraise=True)
    def call():
        return _client().responses.create(
            model=cfg.generation.model, instructions=cfg.system_prompt, input=messages, tools=[tool],
            max_tool_calls=s.max_tool_calls, include=["web_search_call.action.sources"],
            temperature=cfg.generation.temperature, max_output_tokens=cfg.generation.max_tokens)

    try:
        resp = call()
    except NotConfiguredError:
        raise
    except openai.OpenAIError as exc:
        log.error("Web search call failed: %s: %s", type(exc).__name__, str(exc)[:200])
        raise ProviderError("The search service is unavailable.") from exc
    return parse_response(resp, s.official_domains)

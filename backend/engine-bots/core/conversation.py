"""One turn of a conversational bot that answers from a live web search: analyse -> route -> search -> answer -> cite.

No web framework in here. Bot-specific wording comes from the bot's config (BotConfig.conversation) and prompt files.
Greetings and refusals never reach the web search; sensitive data is redacted before any model sees it; an answer with no
web source is never returned.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field

from core import generation, web_search
from core.bot_config import BotConfig
from core.embeddings import ProviderError
from core.web_search import WebSource

log = logging.getLogger("engine.conversation")

INTENTS = ("greeting", "policy_question", "out_of_scope", "account_specific", "advice")
_REFUSE_INTENTS = ("out_of_scope", "account_specific", "advice")

_SENSITIVE = [
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),  # card number
    # "OTP is 482913", "my pin: 4821", "cvv 123" (a postal "PIN code" is not a secret)
    re.compile(r"\b(?:cvv|cvc|otp|pin(?!\s*code)|password|passcode)\b[^\d]{0,15}\d{3,8}\b", re.IGNORECASE),
    re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"),  # Aadhaar
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),  # PAN
    re.compile(r"\baccount\s*(?:no\.?|number)?\W{0,6}\d{9,18}\b", re.IGNORECASE),
]
_REDACTED = "[redacted]"


def redact_sensitive(text: str) -> tuple[str, bool]:
    """Replace OTPs, PINs, card/account/Aadhaar/PAN numbers with [redacted]. Returns (clean text, found anything)."""
    found = False
    for pattern in _SENSITIVE:
        text, n = pattern.subn(_REDACTED, text)
        found = found or n > 0
    return text, found


@dataclass(frozen=True)
class Analysis:
    intent: str
    standalone_question: str
    shared_sensitive_data: bool


def _parse_json(text: str) -> dict | None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            data = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            data = None
    return data if isinstance(data, dict) else None


def _recent(cfg: BotConfig, history: list[dict]) -> list[dict]:
    keep = cfg.history.max_turns * 2
    return history[-keep:] if keep else []


def analyze_turn(cfg: BotConfig, message: str, history: list[dict]) -> Analysis:
    """Intent + standalone question. Any failure falls back to a plain policy question (the turn never crashes)."""
    convo = "\n".join(f"{t['role']}: {t['content']}" for t in _recent(cfg, history)) or "(none)"
    fallback = Analysis("policy_question", message, False)
    try:
        result = generation.chat(
            [{"role": "system", "content": cfg.analyze_prompt},
             {"role": "user", "content": f"<conversation>\n{convo}\n</conversation>\n\n<message>\n{message}\n</message>"}],
            model=cfg.generation.model, temperature=0.0, max_tokens=200, provider=cfg.generation.provider,
        )
    except ProviderError:
        log.warning("Analysis call failed; treating the message as a policy question")
        return fallback
    data = _parse_json(result.text)
    if data is None:
        return fallback
    intent = data.get("intent")
    return Analysis(
        intent=intent if intent in INTENTS else "policy_question",
        standalone_question=str(data.get("standalone_question") or "").strip() or message,
        shared_sensitive_data=data.get("shared_sensitive_data") is True,
    )


@dataclass
class TurnResult:
    content: str
    refused: bool
    intent: str
    question: str  # the (redacted) question that was answered
    sources: list[WebSource] = field(default_factory=list)  # empty when refused
    searches: int = 0
    generation_ms: int | None = None
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


def respond(cfg: BotConfig, message: str, history: list[dict]) -> TurnResult:
    """Run one turn."""
    conv = cfg.conversation
    assert conv is not None and cfg.search is not None, "respond() needs a conversational web-search bot config"
    safe_message, sensitive = redact_sensitive(message)
    safe_history = [{"role": t["role"], "content": redact_sensitive(t["content"])[0]} for t in history]

    analysis = analyze_turn(cfg, safe_message, safe_history)
    notice = conv.sensitive_data_notice if (sensitive or analysis.shared_sensitive_data) else ""

    def reply(text: str, refused: bool, **extra) -> TurnResult:
        text = text.replace("{official_channels}", conv.official_channels)
        content = f"{notice}\n\n{text}" if notice else text
        return TurnResult(content=content, refused=refused, intent=analysis.intent, **{"question": safe_message, **extra})

    if analysis.intent == "greeting":
        return reply(conv.greeting_reply, False)
    if analysis.intent in _REFUSE_INTENTS:
        text = {"out_of_scope": conv.out_of_scope_reply, "account_specific": conv.account_specific_reply,
                "advice": conv.advice_reply}[analysis.intent]
        return reply(text, True)

    question = analysis.standalone_question
    started = time.perf_counter()
    answer = web_search.search_answer(cfg, _recent(cfg, safe_history), question)
    elapsed = int((time.perf_counter() - started) * 1000)
    extra = dict(searches=answer.searches, generation_ms=elapsed, model=cfg.generation.model,
                 prompt_tokens=answer.prompt_tokens, completion_tokens=answer.completion_tokens)

    # Honesty guard: no web source means the model answered from memory (or found nothing): do not pass that on.
    if not answer.sources or not answer.text:
        return reply(cfg.refusal_message, True, question=question, **extra)
    if generation.is_refusal(answer.text, cfg):  # the model itself said it could not find a reliable source
        return reply(answer.text, True, question=question, **extra)
    content = f"{notice}\n\n{answer.text}" if notice else answer.text
    return TurnResult(content=content, refused=False, intent=analysis.intent, question=question,
                      sources=answer.sources, **extra)

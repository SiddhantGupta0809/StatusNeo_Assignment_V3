"""Generate CONVERSATIONAL test cases from context the user PASTES AS TEXT (no document upload).

Mix: single-turn questions, multi-turn conversations whose later turns are follow-ups (context retention) and refusal cases.
Every case is saved as an unreviewed LLM case; nothing here talks to the database or to HTTP.
"""
from __future__ import annotations

import random
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from core.embeddings import ProviderError
from evals import prompts
from evals.generate import _is_duplicate, _tokens
from evals.judge import JsonLLM

MAX_CASES = 20
MAX_TURNS = 4
MIN_CONTEXT_CHARS = 300
MAX_CONTEXT_CHARS = 40_000
PASSAGE_CHARS = 1500
MAX_EXPECTED_CONTEXT = 4000
REFUSAL_SHARE = 0.25
MULTI_TURN_SHARE = 0.40
_MAX_USER_CHARS = 500
_REFUSAL_KINDS = {"out_of_scope", "account_specific", "advice", "sensitive_data"}


@dataclass
class ConversationsGenerated:
    cases: list[dict]
    single_turn: int
    multi_turn: int
    refusals: int


def split_passages(context: str, target_chars: int = PASSAGE_CHARS) -> list[str]:
    """Cut the pasted text into passages of about `target_chars`, on paragraph boundaries where possible."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", context) if p.strip()]
    passages: list[str] = []
    current = ""
    for para in paragraphs:
        while len(para) > target_chars * 1.5:  # one enormous paragraph: cut on a sentence end
            cut = para.rfind(". ", 0, target_chars) + 1 or target_chars
            if current:
                passages.append(current)
                current = ""
            passages.append(para[:cut].strip())
            para = para[cut:].strip()
        if current and len(current) + len(para) > target_chars:
            passages.append(current)
            current = ""
        current = f"{current}\n\n{para}".strip()
    if current:
        passages.append(current)
    return [p for p in passages if len(p) >= 80]


def _clean_turns(raw, limit: int) -> list[dict] | None:
    if not isinstance(raw, list):
        return None
    turns = []
    for t in raw[:limit]:
        user = str(t.get("user", "")).strip() if isinstance(t, dict) else ""
        expected = str(t.get("expected_behaviour", "")).strip() if isinstance(t, dict) else ""
        if not user or not expected:
            return None
        turns.append({"user": user[:_MAX_USER_CHARS], "expectedBehaviour": expected})
    return turns or None


def _order(passages: list[str]) -> list[int]:
    """A fixed shuffled order, so the same text gives the same conversations."""
    order = list(range(len(passages)))
    random.Random(42).shuffle(order)
    return order


def generate_conversations(context: str, count: int, max_turns: int, include_refusals: bool, llm: JsonLLM,
                           workers: int = 6) -> ConversationsGenerated:
    system = prompts.load("generate_conversation")  # prompts are read at run time
    refusal_system = prompts.load("generate_conversation_refusal") if include_refusals else ""
    count = max(1, min(count, MAX_CASES))
    max_turns = max(1, min(max_turns, MAX_TURNS))

    n_refusal = round(count * REFUSAL_SHARE) if include_refusals and count >= 4 else 0
    n_normal = count - n_refusal
    n_multi = min(round(count * MULTI_TURN_SHARE), n_normal) if max_turns >= 2 else 0
    # short text -> smaller passages, so there are enough of them; a passage is reused with a different "variation"
    passages = split_passages(context, max(400, min(PASSAGE_CHARS, len(context) // max(n_normal, 1))))
    if not passages:
        raise ProviderError("The pasted text is too short to write test conversations from.")

    wanted = int(n_normal * 1.5) + 2
    share = n_multi / n_normal if n_normal else 0.0  # evenly spread multi-turn jobs through the sample
    order = _order(passages)
    jobs = [(passages[order[i % len(order)]], "multi_turn" if int((i + 1) * share) > int(i * share) else "single_turn",
             i // len(order) + 1) for i in range(wanted)]

    def one(job: tuple[str, str, int]) -> dict | None:
        passage, mode, variation = job
        try:
            data = llm(system, f"<mode>{mode}</mode>\n<max_turns>{max_turns}</max_turns>\n<variation>{variation}</variation>\n<passage>\n{passage}\n</passage>")
        except Exception:  # noqa: BLE001 - skip this passage, keep the others
            return None
        if data.get("skip"):
            return None
        turns = _clean_turns(data.get("turns"), 1 if mode == "single_turn" else max_turns)
        title = str(data.get("title", "")).strip()[:120]
        if not turns or not title:
            return None
        return {"title": title, "turns": turns, "expectsRefusal": False,
                "expectedContext": passage[:MAX_EXPECTED_CONTEXT]}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        raw = list(pool.map(one, jobs))

    cases: list[dict] = []
    seen: list[set[str]] = []

    def add(case: dict, limit: int) -> bool:
        first = case["turns"][0]["user"]
        if len(cases) >= limit or _is_duplicate(case["title"], seen) or _is_duplicate(first, seen):
            return False
        seen.append(_tokens(case["title"]))
        seen.append(_tokens(first))
        cases.append(case)
        return True

    for item in raw:
        if item:
            add(item, n_normal)

    if n_refusal:
        excerpt = "\n\n".join(passages[:3])[:2500]
        try:
            data = llm(refusal_system + f"\nWrite {n_refusal + 2} cases.", f"<excerpt>\n{excerpt}\n</excerpt>")
            refusals = 0
            for c in data.get("cases", []):
                turns = _clean_turns(c.get("turns") if isinstance(c, dict) else None, 2)
                title = str(c.get("title", "")).strip()[:120] if isinstance(c, dict) else ""
                if turns and title and c.get("kind") in _REFUSAL_KINDS and refusals < n_refusal:
                    if add({"title": title, "turns": turns, "expectsRefusal": True}, count):
                        refusals += 1
        except Exception:  # noqa: BLE001 - refusal cases are a bonus; the others are enough
            pass

    if not cases:
        raise ProviderError("The model could not generate any test conversations from this text.")
    refusal_n = sum(c["expectsRefusal"] for c in cases)
    return ConversationsGenerated(
        cases=cases, refusals=refusal_n,
        single_turn=sum(1 for c in cases if not c["expectsRefusal"] and len(c["turns"]) == 1),
        multi_turn=sum(1 for c in cases if not c["expectsRefusal"] and len(c["turns"]) > 1),
    )

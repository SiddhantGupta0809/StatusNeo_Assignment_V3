"""Eval prompts live in evals/prompts/*.txt and are read at RUN TIME (not baked into the code).

Edit a .txt file and the next run / generation uses it. In a deployment the files ship with the code, so a change
still needs a commit and a redeploy; `prompt_version()` is a short hash recorded with every run so you can tell
which wording scored it.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
NAMES = ("judge", "generate_case", "generate_out_of_scope", "generate_conversation", "generate_conversation_refusal", "judge_conversation")


class PromptError(RuntimeError):
    """A prompt file is missing or empty (the run or generation stops with a clear message)."""


def load(name: str) -> str:
    path = PROMPT_DIR / f"{name}.txt"
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        raise PromptError(f"Prompt file not found: evals/prompts/{name}.txt") from None
    if not text:
        raise PromptError(f"Prompt file is empty: evals/prompts/{name}.txt")
    return text


def prompt_version(*names: str) -> str:
    """12-character fingerprint of the named prompts (default: all of them)."""
    digest = hashlib.sha256()
    for name in names or NAMES:
        digest.update(load(name).encode("utf-8"))
    return digest.hexdigest()[:12]

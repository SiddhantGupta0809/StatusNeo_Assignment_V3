"""Factories for the two outside services a run needs. Tests replace these; nothing else builds clients."""
from __future__ import annotations

from core.embeddings import NotConfiguredError
from core.settings import Settings
from evals import llm as llm_mod
from evals.langsmith_backend import EvalBackend, LangSmithBackend


def make_backend(settings: Settings) -> EvalBackend:
    if not settings.langsmith_api_key:
        raise NotConfiguredError("LANGSMITH_API_KEY is not set")
    return LangSmithBackend(settings.langsmith_api_key, settings.langsmith_endpoint)


def make_judge_llm(settings: Settings):
    model = settings.judge_model
    return lambda system, user: llm_mod.chat_json(model, system, user)


def make_generator_llm(settings: Settings):
    model = settings.test_generator_model
    return lambda system, user: llm_mod.chat_json(model, system, user, max_tokens=1500)

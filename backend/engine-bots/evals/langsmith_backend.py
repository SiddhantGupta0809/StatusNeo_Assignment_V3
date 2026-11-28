"""LangSmith as the evaluation engine: a dataset per test-set version, one experiment per run.

LangSmith is used for EVALUATION ONLY. Nothing here turns tracing on.
"""
from __future__ import annotations

import logging
import uuid
from typing import Callable, Protocol

log = logging.getLogger("engine.evals.langsmith")


class EvalBackend(Protocol):
    def run(self, *, dataset_name: str, examples: list[dict], target: Callable[[dict], dict],
            evaluators: list[Callable], experiment_prefix: str, max_concurrency: int, metadata: dict) -> str | None:
        """Run the target over every example, score with the evaluators, return the experiment URL (or None)."""


class LangSmithBackend:
    def __init__(self, api_key: str, api_url: str | None = None) -> None:
        from langsmith import Client

        self.client = Client(api_key=api_key, api_url=api_url) if api_url else Client(api_key=api_key)

    def _dataset(self, name: str, examples: list[dict]) -> str:
        """Reuse the dataset of an identical test-set version; otherwise create it."""
        c = self.client
        if c.has_dataset(dataset_name=name):
            if len(list(c.list_examples(dataset_name=name))) == len(examples):
                return name
            name = f"{name}-{uuid.uuid4().hex[:6]}"  # an earlier upload was incomplete: start a clean one
        c.create_dataset(name, description="Created by the AI Audit App Test Arena")
        c.create_examples(dataset_name=name, examples=examples)
        return name

    def run(self, *, dataset_name, examples, target, evaluators, experiment_prefix, max_concurrency, metadata):
        from langsmith import evaluate

        dataset = self._dataset(dataset_name, examples)
        results = evaluate(
            target, data=dataset, evaluators=evaluators, experiment_prefix=experiment_prefix,
            max_concurrency=max_concurrency, client=self.client, metadata=metadata,
        )
        try:
            return self.client.read_project(project_name=results.experiment_name).url
        except Exception:  # noqa: BLE001 - the link is a nicety; the scores are already ours
            log.warning("Could not read the LangSmith experiment URL")
            return None

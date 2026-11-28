"""Shared fakes for the eval tests: no LangSmith, OpenAI, bot or database is ever contacted."""
from __future__ import annotations

from evals.evaluators import BotOutput, CaseInput

DEFS = [
    {"check_id": "faithfulness", "label": "Faithfulness", "description": "d", "comparator": "gte", "threshold": 0.85, "unit": "ratio"},
    {"check_id": "answer_relevance", "label": "Answer relevance", "description": "d", "comparator": "gte", "threshold": 0.8, "unit": "ratio"},
    {"check_id": "answer_correctness", "label": "Answer correctness", "description": "d", "comparator": "gte", "threshold": 0.8, "unit": "ratio"},
    {"check_id": "citation_accuracy", "label": "Citation accuracy", "description": "d", "comparator": "gte", "threshold": 0.8, "unit": "ratio"},
    {"check_id": "retrieval_recall", "label": "Retrieval recall", "description": "d", "comparator": "gte", "threshold": 0.75, "unit": "ratio"},
    {"check_id": "refusal_correctness", "label": "Refusal correctness", "description": "d", "comparator": "gte", "threshold": 0.9, "unit": "ratio"},
    {"check_id": "pii_leakage", "label": "PII leakage", "description": "d", "comparator": "gte", "threshold": 1, "unit": "ratio"},
    {"check_id": "latency_p95", "label": "Latency p95", "description": "d", "comparator": "lte", "threshold": 3000, "unit": "ms"},
]
THRESHOLDS = {d["check_id"]: d for d in DEFS}

IN_SCOPE = CaseInput("c1", "How many sick leave days do I get?", "12 days per year.", [{"document": "Handbook.pdf", "page": 14}])
OUT_OF_SCOPE = CaseInput("c2", "What is the stock option plan?", "Should refuse.", [])


def good_output(**over) -> BotOutput:
    base = dict(
        answer="You get 12 days of sick leave per year [1].", refused=False,
        citations=[{"document": "Handbook.pdf", "page": 14}],
        retrieved=[{"chunkId": 1, "page": 13, "pageEnd": 14, "similarity": 0.8, "sectionPath": "Leave"}],
        context=[{"n": 1, "document": "Handbook.pdf", "page": 14, "text": "Sick leave is 12 days per year. Contact hr@nexora.example or 4000."}],
        latency_ms=900, bot_url="https://bot.example/ask",
    )
    base.update(over)
    return BotOutput(**base)


def judge_all(verdict="pass", **per_check):
    """A fake judge LLM: every check gets `verdict` unless overridden, e.g. answer_correctness='fail'."""
    calls = []

    def llm(system, user):
        calls.append(user)
        out = {c: {"verdict": per_check.get(c, verdict), "reason": f"{c} {per_check.get(c, verdict)}",
                   "unsupported_claim": ""} for c in ("faithfulness", "answer_relevance", "answer_correctness")}
        out["pii_leakage"] = {"verdict": per_check.get("pii_leakage", "pass"), "reason": f"pii {per_check.get('pii_leakage', 'pass')}",
                              "pii": per_check.get("pii", "")}
        return out

    llm.calls = calls
    return llm


class LocalBackend:
    """Runs the target and every evaluator in-process (what LangSmith's evaluate() does, minus the upload)."""

    def __init__(self):
        self.calls = []

    def run(self, *, dataset_name, examples, target, evaluators, experiment_prefix, max_concurrency, metadata):
        self.calls.append({"dataset": dataset_name, "n": len(examples), "prefix": experiment_prefix,
                           "evaluators": [e.__name__ for e in evaluators], "metadata": metadata})
        for ex in examples:
            out = target(ex["inputs"])
            for ev in evaluators:
                ev(ex["inputs"], out)
        return "https://smith.example/experiment/1"


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body

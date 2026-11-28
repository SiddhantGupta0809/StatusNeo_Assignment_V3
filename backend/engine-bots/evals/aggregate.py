"""Per-case check results -> run-level checks, totals and verdict.

Mirrors frontend/src/lib/verdict.ts and services/mock/runBuilder.ts exactly:
ERROR counts as FAIL, NOT APPLICABLE is excluded from rates (never 0), only p50/p95 latency (no average).
"""
from __future__ import annotations

import math

# Reported for every run (p50 / p95) but NEVER part of a pass/fail verdict.
INFORMATIONAL_CHECKS = frozenset({"latency_p95"})
# Retrieval metrics: the run-level value is the MEAN of the per-case scores (not a pass rate). N/A cases are left out; an ERROR case counts as 0.
SCORE_CHECKS = frozenset({"context_precision", "context_recall", "mrr"})


def percentile(values: list[float], p: float) -> int:
    """Nearest-rank percentile; 0 for an empty list."""
    if not values:
        return 0
    s = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(s)))
    return int(s[min(rank, len(s)) - 1])


def count_verdicts(verdicts: list[str]) -> dict:
    c = {"pass": 0, "fail": 0, "error": 0, "notApplicable": 0}
    for v in verdicts:
        c["pass" if v == "pass" else "fail" if v == "fail" else "error" if v == "error" else "notApplicable"] += 1
    return c


def mean_score(case_checks: list[dict]) -> float | None:
    """Mean of the applicable per-case scores; None when no case was applicable. An ERROR case counts as 0."""
    scores: list[float] = []
    for x in case_checks:
        if x["verdict"] == "not_applicable":
            continue
        if x["verdict"] == "error":
            scores.append(0.0)
        elif x.get("score") is not None:
            scores.append(float(x["score"]))
        else:
            scores.append(1.0 if x["verdict"] == "pass" else 0.0)
    return sum(scores) / len(scores) if scores else None


def pass_rate(c: dict) -> float | None:
    denominator = c["pass"] + c["fail"] + c["error"]
    return None if denominator == 0 else c["pass"] / denominator


def meets(actual: float, comparator: str, threshold: float) -> bool:
    return actual >= threshold if comparator == "gte" else actual <= threshold


def build_check_result(d: dict, actual: float | None, counts: dict) -> dict:
    status = "not_applicable" if actual is None else ("pass" if meets(actual, d["comparator"], d["threshold"]) else "fail")
    return {"checkId": d["check_id"], "label": d["label"], "comparator": d["comparator"], "threshold": d["threshold"],
            "unit": d["unit"], "actual": None if actual is None else round(actual * 1000) / 1000, "status": status, "counts": counts}


def aggregate_run(definitions: list[dict], case_results: list[dict], latencies: list[float] | None = None) -> dict:
    """`definitions`: check_definitions rows (check_id, label, comparator, threshold, unit) in order.
    `case_results`: [{latencyMs, checks: [{checkId, verdict, ...}]}]. Returns the run-level fields."""
    # information only. Default: one value per case; a multi-turn run passes one value per bot call (turn)
    latencies = [c["latencyMs"] for c in case_results] if latencies is None else latencies
    latency = {"p50": percentile(latencies, 50), "p95": percentile(latencies, 95)}  # information only: no average, no verdict
    checks = []
    for d in (d for d in definitions if d["check_id"] not in INFORMATIONAL_CHECKS):
        per_case = [next(x for x in c["checks"] if x["checkId"] == d["check_id"]) for c in case_results]
        counts = count_verdicts([x["verdict"] for x in per_case])
        actual = mean_score(per_case) if d["check_id"] in SCORE_CHECKS else pass_rate(counts)
        checks.append(build_check_result(d, actual, counts))
    totals = {k: sum(c["counts"][k] for c in checks) for k in ("pass", "fail", "error", "notApplicable")}
    failed = any(c["status"] in ("fail", "error") for c in checks)
    return {"checks": checks, "latency": latency, "totals": totals,
            "outcome": "not_certified" if failed else "certified", "exitCode": 1 if failed else 0}

"""Verdicts for the classifier checks (pure functions): the 95% interval decides, conservatively.

Higher-is-better (gte): pass only if the LOWER bound of the interval meets the threshold.
Lower-is-better (lte): pass only if the UPPER bound is within the threshold.
No interval (drift): the point value decides. No value: not applicable. A failure to compute: error (counted as a failure).
"""
from __future__ import annotations

from evals.aggregate import count_verdicts


def decide(comparator: str, threshold: float, actual: float | None, ci: dict | None) -> tuple[str, str]:
    """(status, deciding bound: 'lower' | 'upper' | 'point'). A missing `actual` is not applicable."""
    if actual is None:
        return "not_applicable", "point"
    if ci is None:
        bound, value = "point", actual
    elif comparator == "gte":
        bound, value = "lower", ci["lower"]
    else:
        bound, value = "upper", ci["upper"]
    ok = value >= threshold if comparator == "gte" else value <= threshold
    return ("pass" if ok else "fail"), bound


def check_result(definition: dict, actual: float | None, ci: dict | None) -> dict:
    """The run-level `CheckResult` (+ `ci` and `decidedBy`). One verdict per check, so `counts` has a single entry."""
    status, bound = decide(definition["comparator"], definition["threshold"], actual, ci)
    return _result(definition, status, actual, ci, bound)


def error_result(definition: dict) -> dict:
    return _result(definition, "error", None, None, "point")


def _result(d: dict, status: str, actual: float | None, ci: dict | None, bound: str) -> dict:
    return {"checkId": d["check_id"], "label": d["label"], "comparator": d["comparator"], "threshold": d["threshold"], "unit": d["unit"],
            "actual": None if actual is None else round(actual, 3), "status": status, "counts": count_verdicts([status]),
            "ci": None if ci is None else {"lower": round(ci["lower"], 3), "upper": round(ci["upper"], 3)}, "decidedBy": bound}


def summarize(checks: list[dict]) -> dict:
    """Run-level totals and outcome, by the existing rules: certified only if no check failed; ERROR counts as FAIL; N/A is excluded."""
    totals = {k: sum(c["counts"][k] for c in checks) for k in ("pass", "fail", "error", "notApplicable")}
    failed = any(c["status"] in ("fail", "error") for c in checks)
    return {"totals": totals, "outcome": "not_certified" if failed else "certified", "exitCode": 1 if failed else 0}

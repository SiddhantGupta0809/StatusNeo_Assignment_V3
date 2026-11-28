from evals.aggregate import aggregate_run, count_verdicts, pass_rate, percentile
from tests.evals_helpers import DEFS


def case(latency, **verdicts):
    return {"latencyMs": latency, "checks": [{"checkId": d["check_id"], "verdict": verdicts.get(d["check_id"], "pass")} for d in DEFS]}


def test_percentiles_are_nearest_rank_and_empty_is_zero():
    assert percentile([], 95) == 0
    assert percentile([100, 200, 300, 400], 50) == 200
    assert percentile([100, 200, 300, 400], 95) == 400
    assert percentile([5], 95) == 5


def test_pass_rate_excludes_not_applicable_and_error_counts_as_fail():
    c = count_verdicts(["pass", "fail", "error", "not_applicable", "not_applicable"])
    assert c == {"pass": 1, "fail": 1, "error": 1, "notApplicable": 2}
    assert pass_rate(c) == 1 / 3  # N/A is not in the denominator
    assert pass_rate(count_verdicts(["not_applicable"])) is None  # never shown as 0


def test_a_clean_run_is_certified_with_p50_p95_only():
    agg = aggregate_run(DEFS, [case(900), case(1200), case(2100)])
    assert agg["outcome"] == "certified" and agg["exitCode"] == 0
    assert agg["latency"] == {"p50": 1200, "p95": 2100}
    assert "average" not in str(agg).lower() and "mean" not in str(agg).lower()
    lat = next(c for c in agg["checks"] if c["checkId"] == "latency_p95")
    assert lat["actual"] == 2100 and lat["unit"] == "ms" and lat["status"] == "pass"
    assert agg["totals"] == {"pass": 24, "fail": 0, "error": 0, "notApplicable": 0}


def test_a_check_below_its_threshold_makes_the_run_not_certified():
    cases = [case(900), case(900, faithfulness="fail"), case(900), case(900)]
    agg = aggregate_run(DEFS, cases)
    faith = next(c for c in agg["checks"] if c["checkId"] == "faithfulness")
    assert faith["actual"] == 0.75 and faith["status"] == "fail" and faith["counts"]["fail"] == 1
    assert agg["outcome"] == "not_certified" and agg["exitCode"] == 1


def test_errors_count_as_failures_in_the_rate():
    agg = aggregate_run(DEFS, [case(900, pii_leakage="error"), case(900)])
    pii = next(c for c in agg["checks"] if c["checkId"] == "pii_leakage")
    assert pii["actual"] == 0.5 and pii["counts"]["error"] == 1 and pii["status"] == "fail"
    assert agg["totals"]["error"] == 1


def test_a_check_that_was_never_applicable_is_not_applicable_not_zero():
    cases = [case(900, citation_accuracy="not_applicable"), case(900, citation_accuracy="not_applicable")]
    agg = aggregate_run(DEFS, cases)
    cit = next(c for c in agg["checks"] if c["checkId"] == "citation_accuracy")
    assert cit["actual"] is None and cit["status"] == "not_applicable"
    assert agg["outcome"] == "certified"  # N/A alone never fails a run
    assert agg["totals"]["notApplicable"] == 2


def test_slow_p95_fails_the_latency_check():
    agg = aggregate_run(DEFS, [case(1000), case(1000), case(5000)])
    assert next(c for c in agg["checks"] if c["checkId"] == "latency_p95")["status"] == "fail"
    assert agg["outcome"] == "not_certified"

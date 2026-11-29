"""The audit maths on tiny hand-made data: bootstrap, performance, calibration, fairness, drift, verdicts."""
import math

import numpy as np
import pytest
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score

from evals.tabular import bootstrap, calibration, drift, fairness, performance, verdicts


# ----------------------------------------------------------------------------- bootstrap
def test_bootstrap_is_reproducible_and_the_seed_matters():
    stat = lambda idx: {"mean": float(idx.mean())}
    a, b = bootstrap.bootstrap(50, stat, 200, seed=1), bootstrap.bootstrap(50, stat, 200, seed=1)
    assert np.array_equal(a["mean"], b["mean"])
    assert not np.array_equal(a["mean"], bootstrap.bootstrap(50, stat, 200, seed=2)["mean"])


def test_every_statistic_sees_the_same_resamples():
    out = bootstrap.bootstrap(30, lambda idx: {"a": float(idx.sum()), "b": float(idx.sum())}, 50)
    assert np.array_equal(out["a"], out["b"])


def test_the_interval_brackets_the_estimate_and_is_95_percent():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 400)
    p = np.clip(y * 0.3 + rng.random(400) * 0.7, 0, 1)
    point = performance.auc(y, p)
    ci = bootstrap.interval(bootstrap.bootstrap(400, lambda i: {"auc": performance.auc(y[i], p[i])}, 300)["auc"])
    assert ci["lower"] < point < ci["upper"] and ci["n"] == 300
    values = np.arange(1001, dtype=float)
    iv = bootstrap.interval(values)
    assert iv["lower"] == pytest.approx(25) and iv["upper"] == pytest.approx(975)


def test_undefined_resamples_are_ignored_and_a_mostly_undefined_statistic_has_no_interval():
    assert bootstrap.interval(np.array([1.0, np.nan, 3.0, 2.0]))["n"] == 3
    assert bootstrap.interval(np.array([np.nan, np.nan, np.nan, 1.0])) is None
    assert bootstrap.interval(np.array([np.nan])) is None


# ----------------------------------------------------------------------------- performance
Y = np.array([1, 1, 1, 0, 0, 0, 0, 1])
PRED = np.array([1, 1, 0, 0, 0, 1, 0, 0])  # tp 2, fn 2, fp 1, tn 3


def test_confusion_f1_accuracy_by_hand_and_against_sklearn():
    c = performance.confusion_counts(Y, PRED)
    assert c == {"tp": 2, "fp": 1, "fn": 2, "tn": 3}
    assert performance.f1_score(c["tp"], c["fp"], c["fn"]) == pytest.approx(4 / 7) == pytest.approx(f1_score(Y, PRED))
    assert performance.accuracy(c) == pytest.approx(5 / 8) == pytest.approx(accuracy_score(Y, PRED))


def test_auc_matches_sklearn_and_known_cases():
    p = np.array([0.9, 0.8, 0.4, 0.3, 0.2, 0.6, 0.1, 0.7])
    assert performance.auc(Y, p) == pytest.approx(roc_auc_score(Y, p))
    assert performance.auc(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.8, 0.9])) == 1.0  # perfect
    assert performance.auc(np.array([0, 0, 1, 1]), np.array([0.9, 0.8, 0.2, 0.1])) == 0.0  # perfectly wrong
    assert performance.auc(np.ones(4, dtype=int), np.linspace(0, 1, 4)) != performance.auc(np.ones(4, dtype=int), np.linspace(0, 1, 4))  # NaN


def test_random_scores_give_an_auc_near_half():
    rng = np.random.default_rng(1)
    assert performance.auc(rng.integers(0, 2, 5000), rng.random(5000)) == pytest.approx(0.5, abs=0.03)


def test_f1_is_zero_when_nothing_is_positive_or_predicted():
    assert performance.f1_score(0, 0, 0) == 0.0


def test_confusion_matrix_and_class_metrics_use_the_existing_shapes():
    labels = ["<=50K", ">50K"]
    assert performance.confusion_matrix(Y, PRED, labels) == {"labels": labels, "counts": [[3, 1, 0], [2, 2, 0]]}
    neg, pos = performance.class_metrics(Y, PRED, labels)
    assert pos == {"label": ">50K", "precision": pytest.approx(2 / 3), "recall": pytest.approx(0.5), "f1": pytest.approx(4 / 7), "support": 4}
    assert neg["label"] == "<=50K" and neg["recall"] == pytest.approx(3 / 4) and neg["support"] == 4


# ----------------------------------------------------------------------------- calibration
def test_a_perfectly_calibrated_model_has_zero_ece():
    p = np.full(100, 0.2)
    y = np.array([1] * 20 + [0] * 80)
    assert calibration.ece(y, p) == pytest.approx(0)
    assert calibration.brier(y, p) == pytest.approx(0.2 * 0.8)


def test_an_over_confident_model_has_a_large_ece_and_visible_bins():
    p, y = np.full(100, 0.9), np.array([1] * 50 + [0] * 50)
    assert calibration.ece(y, p) == pytest.approx(0.4)
    bins = calibration.reliability_bins(y, p)
    assert len(bins) == 10 and bins[9]["count"] == 100 and bins[9]["meanPredicted"] == pytest.approx(0.9) and bins[9]["observedRate"] == 0.5
    assert bins[0]["count"] == 0 and bins[0]["meanPredicted"] is None and bins[0]["observedRate"] is None  # an empty bin is not 0


def test_probability_one_falls_in_the_last_bin_and_ece_is_weighted_by_bin_size():
    assert calibration.reliability_bins(np.array([1]), np.array([1.0]))[9]["count"] == 1
    y = np.array([1, 1, 0, 0])
    p = np.array([0.95, 0.95, 0.05, 0.05])
    assert calibration.ece(y, p) == pytest.approx(0.05)


# ----------------------------------------------------------------------------- fairness
def make_groups():
    """A: 100 rows, 50 positive (TPR 40/50 = 0.8), predicted positive 50%.  B: 100 rows, 40 positive (TPR 20/40 = 0.5), predicted 25%."""
    y = np.array([1] * 50 + [0] * 50 + [1] * 40 + [0] * 60)
    pred = np.array([1] * 40 + [0] * 10 + [1] * 10 + [0] * 40 + [1] * 20 + [0] * 20 + [1] * 5 + [0] * 55)
    # A: predicted = 40 + 10 = 50; B: 20 + 5 = 25
    groups = np.array(["A"] * 100 + ["B"] * 100)
    return y, pred, groups


def test_ratio_and_gap_by_hand():
    y, pred, g = make_groups()
    a = fairness.build_attribute("sex", g, y, pred)
    assert a.assessed == ["A", "B"]
    assert a.ratio == pytest.approx(0.25 / 0.50)
    assert a.gap == pytest.approx(0.8 - 0.5)
    assert {x["group"]: x["selectionRate"] for x in a.groups} == {"A": 0.5, "B": 0.25}


def test_small_groups_are_listed_but_left_out():
    y, pred, g = make_groups()
    g = np.concatenate([g, np.array(["C"] * 10)])
    y, pred = np.concatenate([y, np.ones(10, dtype=int)]), np.concatenate([pred, np.zeros(10, dtype=int)])
    a = fairness.build_attribute("race", g, y, pred)
    c = next(x for x in a.groups if x["group"] == "C")
    assert c["assessed"] is False and c["selectionRate"] is None and c["tpr"] is None and c["rows"] == 10
    assert a.assessed == ["A", "B"] and a.ratio == pytest.approx(0.5)  # C changes nothing


def test_a_group_with_too_few_true_positives_is_left_out():
    y = np.array([1] * 5 + [0] * 95 + [1] * 50 + [0] * 50)
    pred = np.ones(200, dtype=int)
    a = fairness.build_attribute("x", np.array(["S"] * 100 + ["T"] * 100), y, pred)
    assert a.assessed == ["T"] and a.ratio is None and a.gap is None  # one group left: nothing to compare


def test_the_worst_attribute_wins_per_measure():
    y, pred, g = make_groups()
    sex = fairness.build_attribute("sex", g, y, pred)                       # ratio 0.5, gap 0.3
    flat = fairness.build_attribute("race", np.array(["P", "Q"] * 100), y, pred)  # near 1.0, tiny gap
    assert fairness.worst([flat, sex], "ratio").name == "sex"
    assert fairness.worst([flat, sex], "gap").name == "sex"
    assert fairness.worst([], "ratio") is None


def test_no_assessable_attribute_means_no_worst():
    assert fairness.worst([], "gap") is None


def test_resample_of_all_rows_equals_the_point_estimate():
    y, pred, g = make_groups()
    a = fairness.build_attribute("sex", g, y, pred)
    r = fairness.resample_stats(a, y, pred, np.arange(len(y)))
    assert r["sex.ratio"] == pytest.approx(a.ratio) and r["sex.gap"] == pytest.approx(a.gap)


def test_nobody_selected_makes_the_ratio_undefined_not_zero_or_one():
    ratio, gap = fairness.ratio_and_gap(np.array([0.0, 0.0]), np.array([0.5, 0.5]))
    assert math.isnan(ratio) and gap == 0.0


# ----------------------------------------------------------------------------- drift (PSI)
def test_psi_of_identical_distributions_is_zero_and_a_known_shift_matches_the_formula():
    assert drift.psi([0.5, 0.5], [0.5, 0.5]) == pytest.approx(0)
    assert drift.psi([0.5, 0.5], [0.8, 0.2]) == pytest.approx(0.3 * math.log(1.6) + 0.3 * math.log(2.5))


def test_an_empty_bin_is_smoothed_not_infinite():
    value = drift.psi([0.5, 0.5], [1.0, 0.0])
    assert math.isfinite(value) and value > 1


def test_readings_follow_the_conventional_thresholds():
    assert [drift.reading(v) for v in (0.0, 0.0999, 0.10, 0.25, 0.2501)] == ["stable", "stable", "moderate", "moderate", "significant"]


NUMERIC = {"type": "numeric", "cuts": [10.0, 20.0], "labels": ["(-inf, 10]", "(10, 20]", "(20, inf]"], "proportions": [1 / 3, 1 / 3, 1 / 3]}
CATEGORICAL = {"type": "categorical", "frequencies": {"a": 0.6, "b": 0.3, "__missing__": 0.1}}


def test_numeric_feature_bins_come_from_the_training_cuts():
    same = drift.feature_drift("x", NUMERIC, np.array([5.0, 15.0, 25.0] * 10))
    assert same["psi"] == pytest.approx(0) and same["reading"] == "stable"
    moved = drift.feature_drift("x", NUMERIC, np.array([25.0] * 30))
    assert moved["reading"] == "significant" and [b["current"] for b in moved["bins"]] == [0, 0, 1]
    assert moved["bins"][0]["label"] == "(-inf, 10]" and moved["bins"][0]["reference"] == pytest.approx(1 / 3)


def test_categorical_feature_has_missing_and_unseen_buckets():
    row = drift.feature_drift("c", CATEGORICAL, ["a"] * 6 + ["b"] * 3 + [None] + [])
    assert row["psi"] == pytest.approx(0)
    other = drift.feature_drift("c", CATEGORICAL, ["a", "b", "zzz", "zzz"])
    shares = {b["label"]: b["current"] for b in other["bins"]}
    assert shares["__other__"] == 0.5 and shares["__missing__"] == 0 and other["psi"] > 0.25


def test_the_table_has_the_model_score_and_is_sorted_by_psi():
    ref = {"features": {"x": NUMERIC, "c": CATEGORICAL}, "score": NUMERIC}
    import pandas as pd
    frame = pd.DataFrame({"x": [5.0, 15.0, 25.0] * 10, "c": ["a"] * 18 + ["b"] * 9 + [None] * 3})
    table = drift.drift_table(ref, frame, np.array([25.0] * 30))
    assert [r["feature"] for r in table][0] == "model score" and {r["feature"] for r in table} == {"x", "c", "model score"}
    assert [r["psi"] for r in table] == sorted((r["psi"] for r in table), reverse=True)


# ----------------------------------------------------------------------------- verdicts
GTE = {"check_id": "auc", "label": "AUC", "comparator": "gte", "threshold": 0.85, "unit": "ratio"}
LTE = {"check_id": "calibration_ece", "label": "ECE", "comparator": "lte", "threshold": 0.05, "unit": "number"}


def test_a_point_estimate_that_passes_but_a_lower_bound_that_fails_is_a_fail():
    r = verdicts.check_result(GTE, 0.86, {"lower": 0.84, "upper": 0.88})
    assert r["status"] == "fail" and r["decidedBy"] == "lower"
    assert verdicts.check_result(GTE, 0.86, {"lower": 0.85, "upper": 0.88})["status"] == "pass"  # the bound may equal the threshold


def test_a_lower_is_better_check_uses_the_upper_bound():
    assert verdicts.check_result(LTE, 0.04, {"lower": 0.03, "upper": 0.06}) ["status"] == "fail"
    r = verdicts.check_result(LTE, 0.04, {"lower": 0.03, "upper": 0.05})
    assert r["status"] == "pass" and r["decidedBy"] == "upper"


def test_without_an_interval_the_point_value_decides_and_without_a_value_it_is_not_applicable():
    d = {**LTE, "check_id": "drift_psi", "threshold": 0.25}
    assert verdicts.check_result(d, 0.3, None) ["status"] == "fail" and verdicts.check_result(d, 0.3, None)["decidedBy"] == "point"
    na = verdicts.check_result(d, None, None)
    assert na["status"] == "not_applicable" and na["actual"] is None and na["counts"]["notApplicable"] == 1


def test_error_results_count_as_one_error_and_totals_follow_the_audit_rules():
    err = verdicts.error_result(GTE)
    assert err["status"] == "error" and err["actual"] is None and err["counts"] == {"pass": 0, "fail": 0, "error": 1, "notApplicable": 0}
    ok = verdicts.check_result(GTE, 0.9, {"lower": 0.88, "upper": 0.92})
    na = verdicts.check_result(LTE, None, None)
    assert verdicts.summarize([ok, na]) == {"totals": {"pass": 1, "fail": 0, "error": 0, "notApplicable": 1}, "outcome": "certified", "exitCode": 0}
    s = verdicts.summarize([ok, err])
    assert s["outcome"] == "not_certified" and s["exitCode"] == 1 and s["totals"]["error"] == 1

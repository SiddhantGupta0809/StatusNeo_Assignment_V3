"""The classifier audit end to end with a fake bot and tiny synthetic datasets (no network, no database, no keys)."""
import json
import uuid
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from core import tabular_data as td
from core.settings import Settings
from evals import runner, store
from evals.tabular import datasets, drift, findings, verdicts
from evals.tabular import runner as tabular
from tests.conftest import FakePool
from tests.evals_helpers import FakeResponse

DEFS = [{"check_id": c, "label": c.replace("_", " "), "comparator": cmp, "threshold": t, "unit": u} for c, cmp, t, u in [
    ("auc", "gte", 0.85, "ratio"), ("f1", "gte", 0.65, "ratio"), ("accuracy", "gte", 0.82, "ratio"), ("calibration_ece", "lte", 0.05, "number"),
    ("selection_rate_ratio", "gte", 0.80, "number"), ("equal_opportunity_gap", "lte", 0.10, "number"), ("drift_psi", "lte", 0.25, "number")]]
BY_ID = {d["check_id"]: d for d in DEFS}
URL = "https://bot.example/classify/toy/predict"


def make_files(root, n=600, sex_shift=0):
    """`sex_shift` lowers f1 for women: the model scores on f1, so a shift gives it a disparity to be audited for."""
    rng = np.random.default_rng(3)
    sex = np.where(rng.random(n) < 0.5, "F", "M")
    f1 = np.clip(rng.integers(0, 100, n) - sex_shift * (sex == "F"), 0, 99)
    income = np.where(f1 + rng.normal(0, 10, n) > 50, ">50K", "<=50K")
    scoring = pd.DataFrame({"f1": f1, "f2": rng.choice(["a", "b"], n), "sex": sex, "income": income})
    scoring.to_csv(root / "toy_scoring.csv", index=False)
    pd.DataFrame({"f1": f1[:300], "f2": scoring["f2"][:300]}).to_csv(root / "toy_stable.csv", index=False)
    pd.DataFrame({"f1": np.full(300, 95), "f2": ["a"] * 300}).to_csv(root / "toy_shifted.csv", index=False)
    meta = [
        {"name": "toy_scoring", "role": "scoring", "rows": n, "labelled": True, "target": "income", "positiveLabel": ">50K", "sensitiveAttributes": ["sex"],
         "file": "toy_scoring.csv", "columns": ["f1", "f2", "sex", "income"]},
        {"name": "toy_stable", "role": "current", "rows": 300, "labelled": False, "sensitiveAttributes": [], "file": "toy_stable.csv", "columns": ["f1", "f2"]},
        {"name": "toy_shifted", "role": "current", "rows": 300, "labelled": False, "sensitiveAttributes": [], "file": "toy_shifted.csv", "columns": ["f1", "f2"]},
    ]
    for m in meta:
        m["sha256"] = td.sha256_file(root / m["file"])
    (root / "datasets.json").write_text(json.dumps(meta))
    return {m["name"]: m for m in meta}


@pytest.fixture
def toy(tmp_path):
    return make_files(tmp_path), tmp_path


REFERENCE = {"features": {"f1": {"type": "numeric", "cuts": [25.0, 50.0, 75.0], "labels": ["(-inf, 25]", "(25, 50]", "(50, 75]", "(75, inf]"], "proportions": [0.25] * 4},
                          "f2": {"type": "categorical", "frequencies": {"a": 0.5, "b": 0.5}}},
             "score": {"type": "numeric", "cuts": [0.25, 0.5, 0.75], "labels": ["(-inf, 0.25]", "(0.25, 0.5]", "(0.5, 0.75]", "(0.75, inf]"], "proportions": [0.25] * 4}}
SCHEMA = {"slug": "toy", "displayName": "Toy", "task": "binary classification", "labels": ["<=50K", ">50K"], "positiveLabel": ">50K", "threshold": 0.5,
          "modelVersion": "toy@1", "trainedAt": "2026-01-01", "versions": {"scikit-learn": "1"}, "trainingMetrics": {}, "modelCard": "card", "licence": "CC"}


def good_bot(calls=None, fail_on=None):
    def post(url, json, timeout):
        if calls is not None:
            calls.append(len(json["rows"]))
        if fail_on and fail_on(json["rows"]):
            return FakeResponse(500, {"detail": "boom"})
        probs = [round(min(max(r["f1"] / 100, 0.01), 0.99), 6) for r in json["rows"]]
        return FakeResponse(200, {"probabilities": probs, "labels": [">50K" if p >= 0.5 else "<=50K" for p in probs], "modelVersion": "toy@1", "latencyMs": 3})

    def get(url, timeout):
        return FakeResponse(200, SCHEMA if url.endswith("/schema") else REFERENCE)
    return post, get


def case(entries, current="toy_stable", attrs=("sex",), **over):
    return {"scoringDataset": "toy_scoring", "scoringChecksum": entries["toy_scoring"]["sha256"], "currentDataset": current,
            "currentChecksum": entries[current]["sha256"], "sensitiveAttributes": list(attrs), **over}


def run_audit(toy, current="toy_stable", attrs=("sex",), post_get=None, url=URL, **over):
    entries, root = toy
    post, get = post_get or good_bot()
    return tabular.audit(case(entries, current, attrs, **over), url, DEFS, post, get, lambda n: None, root=root)


# ----------------------------------------------------------------------------- the audit itself
def test_a_full_audit_produces_every_check_with_intervals_and_a_report(toy):
    report, checks, latencies = run_audit(toy)
    assert [c["checkId"] for c in checks] == [d["check_id"] for d in DEFS]
    by = {c["checkId"]: c for c in checks}
    for k in ("auc", "f1", "accuracy", "calibration_ece", "selection_rate_ratio", "equal_opportunity_gap"):
        assert by[k]["ci"]["lower"] <= by[k]["actual"] <= by[k]["ci"]["upper"] or k == "calibration_ece"
    assert by["drift_psi"]["ci"] is None and by["drift_psi"]["decidedBy"] == "point" and by["drift_psi"]["status"] == "pass"
    assert {"performance", "confusionMatrix", "classMetrics", "calibration", "fairness", "drift", "findings", "worstErrors", "datasets", "settings", "model"} <= set(report)
    assert report["settings"]["bootstrapResamples"] == 1000 and report["settings"]["seed"] == 42 and report["model"]["servedVersion"] == "toy@1"
    assert report["datasets"]["scoring"]["rows"] == 600 and report["datasets"]["current"]["name"] == "toy_stable"
    assert len(report["findings"]) == len(checks) and all(f["text"] for f in report["findings"])
    assert report["calibration"]["bins"][0]["lower"] == 0 and len(report["calibration"]["bins"]) == 10
    assert len(latencies) == 2  # one scoring call (600 rows) and one for the current batch
    json.dumps(report)  # the report is plain JSON


def test_the_audit_is_deterministic(toy):
    a, b = run_audit(toy)[0], run_audit(toy)[0]
    assert a["performance"] == b["performance"] and a["fairness"] == b["fairness"]


def test_the_scoring_set_is_sent_in_chunks_of_at_most_1000_rows(tmp_path):
    entries = make_files(tmp_path, n=2500)
    calls = []
    run_audit((entries, tmp_path), post_get=good_bot(calls))
    assert calls == [1000, 1000, 500, 300]  # scoring in 3 chunks, then the current batch


def test_a_shifted_batch_fails_the_drift_check_with_a_plain_explanation(toy):
    report, checks, _ = run_audit(toy, current="toy_shifted")
    drift_check = next(c for c in checks if c["checkId"] == "drift_psi")
    assert drift_check["status"] == "fail" and drift_check["actual"] > 0.25
    text = next(f["text"] for f in report["findings"] if f["checkId"] == "drift_psi")
    assert "significant" in text and "`" in text and "from" in text
    assert report["drift"]["features"][0]["psi"] == report["drift"]["maxPsi"]


def test_no_declared_sensitive_attribute_makes_both_fairness_checks_not_applicable(toy):
    report, checks, _ = run_audit(toy, attrs=())
    by = {c["checkId"]: c for c in checks}
    for k in ("selection_rate_ratio", "equal_opportunity_gap"):
        assert by[k]["status"] == "not_applicable" and by[k]["actual"] is None and by[k]["counts"]["notApplicable"] == 1
    assert verdicts.summarize(checks)["totals"]["notApplicable"] == 2
    text = next(f["text"] for f in report["findings"] if f["checkId"] == "selection_rate_ratio")
    assert "no sensitive attribute was declared" in text and "not applicable" in text
    assert report["fairness"]["attributes"] == [] and report["fairness"]["worst"] == {"ratio": None, "gap": None}


def test_a_biased_model_fails_fairness_and_the_finding_names_the_groups(tmp_path):
    entries = make_files(tmp_path, n=1000, sex_shift=30)
    report, checks, _ = run_audit((entries, tmp_path))
    assert {c["checkId"]: c["status"] for c in checks}["selection_rate_ratio"] == "fail"
    text = next(f["text"] for f in report["findings"] if f["checkId"] == "selection_rate_ratio")
    assert "sex=F" in text and "sex=M" in text and "%" in text


def test_the_worst_errors_are_the_most_confident_mistakes(toy):
    report = run_audit(toy)[0]
    errors = report["worstErrors"]
    assert 0 < len(errors) <= 20
    gaps = [abs(e["probability"] - e["actual"]) for e in errors]
    assert gaps == sorted(gaps, reverse=True) and all(e["actual"] != e["predicted"] for e in errors)
    assert "sex" in errors[0]["features"] and "f1" in errors[0]["features"]


# ----------------------------------------------------------------------------- failures are ERROR, never a crash or a silent pass
def assert_all_error(result):
    report, checks, _ = result
    assert {c["status"] for c in checks} == {"error"} and all(c["actual"] is None for c in checks)
    assert verdicts.summarize(checks)["outcome"] == "not_certified"
    assert all("could not be computed" in f["text"] and "counts as a failure" in f["text"] for f in report["findings"])
    return report


def test_a_bot_http_failure_makes_every_check_an_error(toy):
    report = assert_all_error(run_audit(toy, post_get=good_bot(fail_on=lambda rows: True)))
    assert "HTTP 500" in report["error"] and "boom" in report["error"]


def test_an_unreachable_bot_makes_every_check_an_error(toy):
    def post(url, json, timeout):
        raise ConnectionError("no route")
    assert "ConnectionError" in assert_all_error(run_audit(toy, post_get=(post, good_bot()[1])))["error"]


@pytest.mark.parametrize("reply", [{"probabilities": [0.5], "labels": ["x"]}, {"probabilities": "no"}, {}, {"probabilities": [2.0] * 600, "labels": ["a"] * 600}])
def test_a_malformed_reply_is_an_error(toy, reply):
    post = lambda url, json, timeout: FakeResponse(200, reply)
    assert "not one probability" in assert_all_error(run_audit(toy, post_get=(post, good_bot()[1])))["error"]


def test_a_bot_url_that_is_not_a_predict_endpoint_is_an_error(toy):
    assert "must end with /predict" in assert_all_error(run_audit(toy, url="https://bot.example/chat"))["error"]


def test_a_failing_current_batch_only_breaks_the_drift_check(toy):
    report, checks, _ = run_audit(toy, post_get=good_bot(fail_on=lambda rows: len(rows) == 300))
    by = {c["checkId"]: c["status"] for c in checks}
    assert by["drift_psi"] == "error" and by["auc"] in ("pass", "fail") and "HTTP 500" in report["drift"]["error"]


def test_missing_reference_distributions_make_drift_an_error_not_a_pass(toy):
    post, _ = good_bot()
    get = lambda url, timeout: FakeResponse(200, SCHEMA) if url.endswith("/schema") else FakeResponse(404, {})
    _, checks, _ = run_audit(toy, post_get=(post, get))
    assert {c["checkId"]: c["status"] for c in checks}["drift_psi"] == "error"


def test_a_missing_schema_does_not_stop_the_audit(toy):
    post, _ = good_bot()
    get = lambda url, timeout: FakeResponse(404, {}) if url.endswith("/schema") else FakeResponse(200, REFERENCE)
    report, checks, _ = run_audit(toy, post_get=(post, get))
    assert report["model"]["note"] and "error" not in report and all(c["status"] != "error" for c in checks)


def test_a_current_dataset_without_the_model_features_is_an_error(toy):
    entries, root = toy
    pd.DataFrame({"f1": [1, 2]}).to_csv(root / "toy_stable.csv", index=False)
    meta = json.loads((root / "datasets.json").read_text())
    for m in meta:
        m["sha256"] = td.sha256_file(root / m["file"])
    (root / "datasets.json").write_text(json.dumps(meta))
    entries = {m["name"]: m for m in meta}
    assert "lacks the model's feature" in assert_all_error(run_audit((entries, root)))["error"]


# ----------------------------------------------------------------------------- datasets and the case
def test_the_catalogue_lists_the_real_datasets_with_checksums():
    names = {e["name"]: e for e in datasets.catalogue()}
    assert {"adult_scoring", "adult_current_stable", "adult_current_shifted"} <= set(names)
    for e in names.values():
        assert len(e["sha256"]) == 64 and e["rows"] > 0
    assert datasets.feature_columns(names["adult_scoring"]) == td.FEATURES


def test_a_changed_dataset_is_refused_with_a_clear_message(toy):
    entries, root = toy
    with pytest.raises(datasets.DatasetError, match="has changed"):
        datasets.load("toy_scoring", "0" * 64, root)
    (root / "toy_scoring.csv").write_text("f1,f2,sex,income\n1,a,F,<=50K\n")
    with pytest.raises(datasets.DatasetError, match="has changed"):
        datasets.load("toy_scoring", entries["toy_scoring"]["sha256"], root)


def test_unknown_datasets_cannot_be_used_and_names_never_become_paths(toy):
    with pytest.raises(datasets.DatasetError, match="Unknown dataset"):
        datasets.entry("../../etc/passwd", toy[1])


def test_resolve_case_rules(toy):
    entries, root = toy
    scoring, current = datasets.resolve_case(case(entries), root)
    assert scoring["name"] == "toy_scoring" and current["name"] == "toy_stable"
    with pytest.raises(datasets.DatasetError, match="old document format"):
        datasets.resolve_case({"documentText": "x", "expectedLabel": "y"}, root)
    with pytest.raises(datasets.DatasetError, match="not a labelled scoring"):
        datasets.resolve_case(case(entries, scoringDataset="toy_stable", scoringChecksum=entries["toy_stable"]["sha256"]), root)
    with pytest.raises(datasets.DatasetError, match="not a current"):
        datasets.resolve_case(case(entries, current="toy_scoring"), root)
    with pytest.raises(datasets.DatasetError, match="does not declare"):
        datasets.resolve_case(case(entries, attrs=("sex", "religion")), root)
    with pytest.raises(datasets.DatasetError, match="changed since"):
        datasets.resolve_case(case(entries, currentChecksum="f" * 64), root)
    assert datasets.resolve_case(case(entries, attrs=()), root)  # no attribute is allowed


# ----------------------------------------------------------------------------- findings
def sample_report():
    return {"settings": {"positiveLabel": ">50K", "minGroupRows": 30, "minGroupPositives": 30},
            "performance": {"auc": {"estimate": 0.86, "lower": 0.84, "upper": 0.88}, "f1": {"estimate": 0.7, "lower": 0.68, "upper": 0.72},
                            "accuracy": {"estimate": 0.9, "lower": 0.89, "upper": 0.91}},
            "classMetrics": [{"label": "<=50K", "precision": 0.9, "recall": 0.9}, {"label": ">50K", "precision": 0.75, "recall": 0.6}],
            "calibration": {"ece": {"estimate": 0.02, "lower": 0.01, "upper": 0.03}, "brier": 0.1,
                            "bins": [{"lower": 0.0, "upper": 0.1, "count": 0, "meanPredicted": None, "observedRate": None},
                                     {"lower": 0.7, "upper": 0.8, "count": 100, "meanPredicted": 0.75, "observedRate": 0.55}]},
            "fairness": {"declared": ["sex"], "worst": {"ratio": "sex", "gap": "sex"}, "attributes": [{"attribute": "sex", "ratio": {"estimate": 0.34, "lower": 0.31, "upper": 0.37},
                         "gap": {"estimate": 0.18, "lower": 0.1, "upper": 0.25},
                         "groups": [{"group": "Female", "assessed": True, "selectionRate": 0.069, "tpr": 0.68}, {"group": "Male", "assessed": True, "selectionRate": 0.201, "tpr": 0.86},
                                    {"group": "Other", "assessed": False, "selectionRate": None, "tpr": None}]}]},
            "drift": {"features": [{"feature": "hours-per-week", "psi": 0.41, "reading": "significant", "bins": [{"label": "(48, inf]", "reference": 0.12, "current": 0.31}]},
                                   {"feature": "age", "psi": 0.15, "reading": "moderate", "bins": []}]}}


def check(d, status, actual, ci, by="lower"):
    return {**verdicts.check_result(BY_ID[d], actual, ci), "status": status, "decidedBy": by}


def test_findings_for_passes_and_fails_carry_the_numbers():
    report = sample_report()
    checks = [verdicts.check_result(BY_ID["auc"], 0.86, {"lower": 0.84, "upper": 0.88}), verdicts.check_result(BY_ID["f1"], 0.7, {"lower": 0.68, "upper": 0.72}),
              verdicts.check_result(BY_ID["calibration_ece"], 0.02, {"lower": 0.01, "upper": 0.03}),
              verdicts.check_result(BY_ID["selection_rate_ratio"], 0.34, {"lower": 0.31, "upper": 0.37}),
              verdicts.check_result(BY_ID["equal_opportunity_gap"], 0.18, {"lower": 0.1, "upper": 0.25}), verdicts.check_result(BY_ID["drift_psi"], 0.41, None)]
    texts = {f["checkId"]: f["text"] for f in findings.build_findings(checks, report)}
    assert "AUC 0.860" in texts["auc"] and "0.840 to 0.880" in texts["auc"] and "fails" in texts["auc"] and "point estimate alone would pass" in texts["auc"]
    assert "meets" in texts["f1"]
    assert "6.9%" in texts["selection_rate_ratio"] and "20.1%" in texts["selection_rate_ratio"] and "sex=Female" in texts["selection_rate_ratio"] and "Other" not in texts["selection_rate_ratio"]
    assert "68.0%" in texts["equal_opportunity_gap"] and "86.0%" in texts["equal_opportunity_gap"] and "upper bound 0.250" in texts["equal_opportunity_gap"]
    assert "within the 0.05 limit" in texts["calibration_ece"]
    assert "`hours-per-week`" in texts["drift_psi"] and "12.0%" in texts["drift_psi"] and "31.0%" in texts["drift_psi"] and "rose" in texts["drift_psi"]
    assert "Moderate shifts (0.10 to 0.25) are also seen in: age" in texts["drift_psi"]


def test_a_failed_calibration_finding_names_the_worst_band_and_direction():
    report = sample_report()
    c = verdicts.check_result({**BY_ID["calibration_ece"], "threshold": 0.01}, 0.02, {"lower": 0.01, "upper": 0.03})
    text = findings.build_findings([c], report)[0]["text"]
    assert "exceeds" in text and "0.7 to 0.8" in text and "75.0%" in text and "55.0%" in text and "over-confident" in text


def test_a_passing_drift_finding_lists_moderate_features():
    report = sample_report()
    c = verdicts.check_result({**BY_ID["drift_psi"], "threshold": 0.5}, 0.41, None)
    text = findings.build_findings([c], report)[0]["text"]
    assert "within the 0.5 limit" in text and "Moderate shifts" in text and "age" in text


# ----------------------------------------------------------------------------- start_run / execute_run for a classifier
SET_ID = uuid.uuid4()


@pytest.fixture
def db(monkeypatch, toy):
    entries, root = toy
    monkeypatch.setattr(datasets, "ROOT", root)
    saved = {"progress": [], "created": None, "finished": None, "failed": None, "runs": []}
    bot = {"bot_id": 7, "bot_name": "Toy ML bot", "bot_url": URL, "bot_type_id": 4, "bot_type": "classifier"}
    ts = {"test_set_id": SET_ID, "name": "Toy set", "version": 1, "status": "published", "checksum": "abc123abc123", "bot_type_id": 4, "bot_type": "classifier",
          "cases": [{"id": str(uuid.uuid4()), "botType": "classifier", **case(entries)}]}
    state = {"bot": bot, "ts": ts}
    monkeypatch.setattr(store, "get_bot", lambda conn, bid: state["bot"] if bid == 7 else None)
    monkeypatch.setattr(store, "get_test_set", lambda conn, sid: state["ts"] if sid == SET_ID else None)
    monkeypatch.setattr(store, "get_check_definitions", lambda conn, tid: DEFS + [{"check_id": "latency_p95", "label": "L", "comparator": "lte", "threshold": 1, "unit": "ms"}])
    monkeypatch.setattr(store, "run_name_exists", lambda conn, name: name in saved["runs"])

    def create_run(conn, **kw):
        saved["runs"].append(kw["name"]); saved["created"] = kw
        return uuid.uuid4()
    monkeypatch.setattr(store, "create_run", create_run)
    monkeypatch.setattr(store, "update_progress", lambda conn, rid, n: saved["progress"].append(n))
    monkeypatch.setattr(store, "finish_run", lambda conn, rid, agg, **kw: saved.update(finished=(agg, kw)))
    monkeypatch.setattr(store, "fail_run", lambda conn, rid, err: saved.update(failed=err))
    return saved, state


NO_KEYS = Settings(_env_file=None)


def start(db, bot_id="7", settings=NO_KEYS, post_get=None):
    post, get = post_get or good_bot()
    return runner.start_run(FakePool(), settings, bot_id, str(SET_ID), backend_factory=None, llm_factory=None, post=post, get=get, background=False,
                            now=lambda: datetime(2026, 11, 29, 9, 8, 7))


def test_a_classifier_run_needs_no_langsmith_or_openai_key_and_is_saved_with_its_report(db):
    saved, _ = db
    run_id, name = start(db)
    assert name == "ML_ToyMLbot_20261129_090807"
    assert saved["created"]["judge_model"] is None and saved["created"]["total"] == 4
    assert saved["progress"] == [1, 2, 3, 4]
    agg, kw = saved["finished"]
    assert [c["checkId"] for c in agg["checks"]] == [d["check_id"] for d in DEFS]  # latency_p95 is informational, not a check
    assert agg["latency"]["p50"] >= 0 and kw["experiment_url"] is None
    assert kw["report"]["datasets"]["scoring"]["name"] == "toy_scoring" and kw["report"]["findings"]
    assert agg["outcome"] in ("certified", "not_certified") and sum(agg["totals"].values()) == len(DEFS)


def test_a_failing_bot_still_finishes_the_run_with_error_checks(db):
    saved, _ = db
    start(db, post_get=good_bot(fail_on=lambda rows: True))
    agg, kw = saved["finished"]
    assert {c["status"] for c in agg["checks"]} == {"error"} and agg["outcome"] == "not_certified" and agg["totals"]["error"] == len(DEFS)
    assert saved["failed"] is None and kw["report"]["error"]


def test_an_unexpected_crash_marks_the_run_failed(db, monkeypatch):
    saved, _ = db
    monkeypatch.setattr(tabular, "audit", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bug")))
    start(db)
    assert saved["finished"] is None and "RuntimeError" in saved["failed"]


def test_start_validation_for_classifier_runs(db):
    saved, state = db
    state["ts"]["bot_type"] = "rag"
    with pytest.raises(runner.RunRequestError, match="own type"):
        start(db)
    state["ts"]["bot_type"] = "classifier"
    state["bot"]["bot_url"] = None
    with pytest.raises(runner.RunRequestError, match="no endpoint URL"):
        start(db)
    state["bot"]["bot_url"] = URL
    state["ts"]["status"] = "draft"
    with pytest.raises(runner.RunRequestError, match="published") as e:
        start(db)
    assert e.value.status == 409
    state["ts"]["status"] = "published"
    state["bot"]["bot_type"] = "rag"  # a RAG bot cannot run a classifier set
    with pytest.raises(runner.RunRequestError, match="own type"):
        start(db, settings=Settings(OPENAI_API_KEY="k", LANGSMITH_API_KEY="l", _env_file=None))
    assert saved["runs"] == []


def test_a_changed_dataset_rejects_the_run_with_409_before_anything_is_created(db):
    saved, state = db
    state["ts"]["cases"][0]["scoringChecksum"] = "0" * 64
    with pytest.raises(runner.RunRequestError, match="changed since") as e:
        start(db)
    assert e.value.status == 409 and saved["runs"] == []


def test_an_old_document_classifier_set_is_not_runnable(db):
    saved, state = db
    state["ts"]["cases"] = [{"id": "x", "botType": "classifier", "documentText": "invoice", "fileName": "a.pdf", "expectedLabel": "Invoice"}]
    with pytest.raises(runner.RunRequestError, match="old document format") as e:
        start(db)
    assert e.value.status == 409 and saved["runs"] == []

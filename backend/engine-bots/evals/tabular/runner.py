"""Run a CLASSIFIER test set: score the labelled dataset and the current batch through the bot's `predict-batch`, compute every audit
metric with plain numpy / scikit-learn, decide the verdicts, write the plain-language findings and save the report.

No LangSmith and no LLM: these are exact computations. The bot is a black box over HTTP (only `predict-batch` scores rows); the model's
documentation (`schema`) and the training distributions (`reference`, the PSI baseline) are read from the same server.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Callable

import httpx
import numpy as np
import pandas as pd

from core.settings import Settings
from evals import store
from evals.aggregate import percentile
from evals.tabular import bootstrap, calibration, datasets, drift, fairness, performance, verdicts
from evals.tabular.findings import build_findings

log = logging.getLogger("engine.evals.tabular")
BOT_TIMEOUT_S = 60
DOC_TIMEOUT_S = 15
CHUNK_ROWS = 1000
PROGRESS_STEPS = 4  # loading, scoring, bootstrapping, writing
WORST_ERRORS = 20
CHECKS = ("auc", "f1", "accuracy", "calibration_ece", "selection_rate_ratio", "equal_opportunity_gap", "drift_psi")


class ScoringError(Exception):
    """The bot could not score the rows (a clear message; every check that needs them becomes ERROR)."""


# ------------------------------------------------------------------ talking to the bot
def _base(url: str) -> str:
    if not url.rstrip("/").endswith("/predict"):
        raise ScoringError("The bot URL must end with /predict (for example https://host/classify/adult_logreg/predict).")
    return url.rstrip("/").rsplit("/", 1)[0]


def _rows(frame: pd.DataFrame) -> list[dict]:
    """JSON-ready rows; a missing value is null."""
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def score_rows(base: str, frame: pd.DataFrame, post: Callable) -> tuple[np.ndarray, list[str], str, list[int]]:
    """(probabilities, labels, model version, latency of every call in ms) for all rows, in chunks."""
    probs: list[float] = []
    labels: list[str] = []
    latencies: list[int] = []
    version = ""
    rows = _rows(frame)
    for start in range(0, len(rows), CHUNK_ROWS):
        chunk = rows[start:start + CHUNK_ROWS]
        began = time.perf_counter()
        try:
            resp = post(f"{base}/predict-batch", json={"rows": chunk}, timeout=BOT_TIMEOUT_S)
            latencies.append(int((time.perf_counter() - began) * 1000))
            if resp.status_code != 200:
                detail = ""
                try:
                    detail = str(resp.json().get("detail", ""))[:200]
                except Exception:  # noqa: BLE001
                    pass
                raise ScoringError(f"The bot answered HTTP {resp.status_code} {detail}".strip())
            data = resp.json()
        except ScoringError:
            raise
        except Exception as exc:  # noqa: BLE001 - timeouts, DNS, bad JSON ...
            raise ScoringError(f"The bot could not be reached ({type(exc).__name__}: {str(exc)[:150]})") from None
        p, lab = data.get("probabilities"), data.get("labels")
        if (not isinstance(p, list) or not isinstance(lab, list) or len(p) != len(chunk) or len(lab) != len(chunk)
                or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1 for x in p)):
            raise ScoringError("The bot's reply is not one probability (0 to 1) and one label for every row sent.")
        probs += [float(x) for x in p]
        labels += [str(x) for x in lab]
        version = str(data.get("modelVersion", version))
    return np.array(probs), labels, version, latencies


def fetch_json(url: str, get: Callable) -> dict | None:
    """Model documentation is best-effort: None when it is not available."""
    try:
        resp = get(url, timeout=DOC_TIMEOUT_S)
        return resp.json() if resp.status_code == 200 else None
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ the maths, assembled
def _estimate(point: float, values: np.ndarray) -> dict:
    ci = bootstrap.interval(values)
    return {"estimate": point, "lower": None if ci is None else ci["lower"], "upper": None if ci is None else ci["upper"]}


def _bounds(m: dict | None) -> dict | None:
    return None if m is None or m["lower"] is None else {"lower": m["lower"], "upper": m["upper"]}


def compute_report(y: np.ndarray, p: np.ndarray, pred: np.ndarray, attributes: list[fairness.Attribute], labels: list[str],
                   resamples: int = bootstrap.RESAMPLES, seed: int = bootstrap.SEED) -> dict:
    """Performance, calibration and fairness with bootstrap intervals (one pass over the SAME resamples)."""
    def statistics(idx: np.ndarray) -> dict[str, float]:
        out = performance.point_metrics(y[idx], p[idx], pred[idx])
        out["ece"] = calibration.ece(y[idx], p[idx])
        for a in attributes:
            out.update(fairness.resample_stats(a, y, pred, idx))
        return out

    boot = bootstrap.bootstrap(len(y), statistics, resamples, seed)
    point = performance.point_metrics(y, p, pred)
    attr_out = []
    for a in attributes:
        attr_out.append({"attribute": a.name, "groups": a.groups,
                         "ratio": None if a.ratio is None else _estimate(a.ratio, boot[f"{a.name}.ratio"]),
                         "gap": None if a.gap is None else _estimate(a.gap, boot[f"{a.name}.gap"])})
    worst_ratio, worst_gap = fairness.worst(attributes, "ratio"), fairness.worst(attributes, "gap")
    return {
        "performance": {k: _estimate(point[k], boot[k]) for k in ("auc", "f1", "accuracy")},
        "confusionMatrix": performance.confusion_matrix(y, pred, labels), "classMetrics": performance.class_metrics(y, pred, labels),
        "calibration": {"ece": _estimate(calibration.ece(y, p), boot["ece"]), "brier": calibration.brier(y, p), "bins": calibration.reliability_bins(y, p)},
        "fairness": {"declared": [a.name for a in attributes], "attributes": attr_out,
                     "worst": {"ratio": worst_ratio.name if worst_ratio else None, "gap": worst_gap.name if worst_gap else None}},
    }


def worst_errors(frame: pd.DataFrame, y: np.ndarray, p: np.ndarray, pred: np.ndarray, limit: int = WORST_ERRORS) -> list[dict]:
    """The most confident mistakes (largest gap between the probability and the truth), for inspection."""
    wrong = np.flatnonzero(pred != y)
    order = wrong[np.argsort(-np.abs(p[wrong] - y[wrong]), kind="stable")][:limit]
    return [{"row": int(i), "actual": int(y[i]), "predicted": int(pred[i]), "probability": float(p[i]),
             "features": {k: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)) for k, v in frame.iloc[i].items()}} for i in order]


def check_values(report: dict) -> dict[str, tuple[float | None, dict | None]]:
    """check id -> (value, interval) from the report; (None, None) = not applicable."""
    perf, cal, fair = report["performance"], report["calibration"], report["fairness"]
    out = {k: (perf[k]["estimate"], _bounds(perf[k])) for k in ("auc", "f1", "accuracy")}
    out["calibration_ece"] = (cal["ece"]["estimate"], _bounds(cal["ece"]))
    for check, kind in (("selection_rate_ratio", "ratio"), ("equal_opportunity_gap", "gap")):
        attr = next((a for a in fair["attributes"] if a["attribute"] == fair["worst"][kind]), None)
        out[check] = (None, None) if attr is None else (attr[kind]["estimate"], _bounds(attr[kind]))
    return out


# ------------------------------------------------------------------ the run
def _save(pool, run_id: uuid.UUID, report: dict, checks: list[dict], latencies: list[int], started: float) -> None:
    summary = verdicts.summarize(checks)
    agg = {"checks": checks, "latency": {"p50": percentile(latencies, 50), "p95": percentile(latencies, 95)}, **summary}
    with pool.connection() as conn:
        store.finish_run(conn, run_id, agg, duration_sec=max(1, round(time.perf_counter() - started)), experiment_url=None, report=report)


def _progress(pool, run_id: uuid.UUID, n: int) -> None:
    try:
        with pool.connection() as conn:
            store.update_progress(conn, run_id, n)
    except Exception:  # noqa: BLE001 - progress is cosmetic
        log.warning("Could not update run progress")


def audit(case: dict, bot_url: str, definitions: list[dict], post: Callable, get: Callable, progress: Callable[[int], None],
          root=None) -> tuple[dict, list[dict], list[int]]:
    """The whole audit. Returns (report, run-level checks, call latencies). Never raises for a bot/model failure: that is ERROR."""
    wanted = [d for d in definitions if d["check_id"] in CHECKS]
    scoring, scoring_df = datasets.load(case["scoringDataset"], case["scoringChecksum"], root)
    current, current_df = datasets.load(case["currentDataset"], case["currentChecksum"], root)
    declared = list(case.get("sensitiveAttributes") or [])
    features = datasets.feature_columns(scoring)
    report: dict = {"datasets": {"scoring": {"name": scoring["name"], "rows": len(scoring_df), "sha256": scoring["sha256"]},
                                 "current": {"name": current["name"], "rows": len(current_df), "sha256": current["sha256"]}},
                    "settings": {"positiveLabel": scoring["positiveLabel"], "bootstrapResamples": bootstrap.RESAMPLES, "seed": bootstrap.SEED,
                                 "minGroupRows": fairness.MIN_GROUP_ROWS, "minGroupPositives": fairness.MIN_GROUP_POSITIVES,
                                 "sensitiveAttributes": declared, "features": features},
                    "notes": case.get("notes") or ""}
    latencies: list[int] = []
    progress(1)

    def failed(message: str) -> tuple[dict, list[dict], list[int]]:
        report["error"] = message
        checks = [verdicts.error_result(d) for d in wanted]
        report["findings"] = build_findings(checks, report)
        return report, checks, latencies

    try:
        base = _base(bot_url)
        missing = [f for f in features if f not in current_df.columns]
        if missing:
            return failed(f"The current dataset lacks the model's feature column(s): {', '.join(missing)}.")
        schema, reference = fetch_json(f"{base}/schema", get), fetch_json(f"{base}/reference", get)
        report["model"] = ({k: schema.get(k) for k in ("slug", "displayName", "task", "labels", "positiveLabel", "threshold", "modelVersion", "trainedAt",
                                                       "versions", "trainingMetrics", "modelCard", "licence")} if schema else {"note": "The bot publishes no schema."})
        probs, labels_out, version, latencies = score_rows(base, scoring_df[features], post)
    except ScoringError as exc:
        return failed(str(exc))
    progress(2)

    positive = scoring["positiveLabel"]
    names = [*(l for l in schema["labels"] if l != positive), positive] if schema else [f"not {positive}", positive]  # [negative, positive]
    y = (scoring_df[scoring["target"]].to_numpy() == positive).astype(int)
    pred = np.array([1 if lab == positive else 0 for lab in labels_out])
    attributes = [fairness.build_attribute(a, scoring_df[a].to_numpy(), y, pred) for a in declared]
    report["settings"]["threshold"] = schema.get("threshold") if schema else None
    report["model"]["servedVersion"] = version
    report.update(compute_report(y, probs, pred, attributes, names))
    report["worstErrors"] = worst_errors(scoring_df, y, probs, pred)
    progress(3)

    values = check_values(report)
    drift_error = None
    try:
        if reference is None:
            raise ScoringError("The bot publishes no training reference distributions (GET .../reference), so drift cannot be measured.")
        cur_probs, _, _, cur_latencies = score_rows(base, current_df[features], post)
        latencies += cur_latencies
        table = drift.drift_table(reference, current_df, cur_probs)
        report["drift"] = {"features": table, "maxPsi": table[0]["psi"], "maxFeature": table[0]["feature"]}
        values["drift_psi"] = (table[0]["psi"], None)
    except ScoringError as exc:
        drift_error = str(exc)
        report["drift"] = {"features": [], "error": drift_error}
    checks = [verdicts.error_result(d) if d["check_id"] == "drift_psi" and drift_error else verdicts.check_result(d, *values[d["check_id"]]) for d in wanted]
    if drift_error:
        report["error"] = drift_error
    report["findings"] = build_findings(checks, report)
    return report, checks, latencies


def execute_run(pool, *, run_id: uuid.UUID, bot: dict, test_set: dict, definitions: list[dict], settings: Settings,
                backend=None, llm=None, name: str, post: Callable = httpx.post, get: Callable = httpx.get) -> None:
    """Runs in a background thread. Any unexpected failure marks the run 'failed' with a short message."""
    started = time.perf_counter()
    try:
        report, checks, latencies = audit(test_set["cases"][0], bot["bot_url"], definitions, post, get, lambda n: _progress(pool, run_id, n))
        _progress(pool, run_id, 4)
        _save(pool, run_id, report, checks, latencies, started)
    except Exception as exc:  # noqa: BLE001
        log.exception("Run %s failed", run_id)
        try:
            with pool.connection() as conn:
                store.fail_run(conn, run_id, f"{type(exc).__name__}: {str(exc)[:300]}")
        except Exception:  # noqa: BLE001
            log.exception("Could not record the failure of run %s", run_id)

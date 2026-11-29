"""Population stability index (PSI): how far a current batch has moved from the training data (pure functions).

PSI = sum over bins of (current share - reference share) * ln(current share / reference share); a share below EPSILON is raised to EPSILON
so an empty bin never gives an infinite value. Conventional reading: < 0.10 stable, 0.10 to 0.25 moderate, > 0.25 significant.
The bins come from the TRAINING data (numeric: training quantiles, categorical: category frequencies), stored in the model metadata.
"""
from __future__ import annotations

import numpy as np

from core import tabular_data as td

SCORE = "model score"  # the row for the predicted probability
STABLE_BELOW = 0.10
SIGNIFICANT_ABOVE = 0.25


def psi(reference: list[float], current: list[float], epsilon: float = td.PSI_EPSILON) -> float:
    r = np.clip(np.asarray(reference, dtype=float), epsilon, None)
    c = np.clip(np.asarray(current, dtype=float), epsilon, None)
    return float(np.sum((c - r) * np.log(c / r)))


def reading(value: float) -> str:
    return "stable" if value < STABLE_BELOW else "moderate" if value <= SIGNIFICANT_ABOVE else "significant"


def _numeric_shares(spec: dict, values: np.ndarray) -> tuple[list[str], list[float], list[float]]:
    clean = values[~np.isnan(values)]
    counts = np.bincount(td.numeric_bin_index(clean, spec["cuts"]), minlength=len(spec["cuts"]) + 1)
    return spec["labels"], spec["proportions"], td.proportions(counts)


def _categorical_shares(spec: dict, values: list) -> tuple[list[str], list[float], list[float]]:
    reference = spec["frequencies"]
    buckets = [*reference, td.OTHER]  # a category never seen in training goes to one extra bucket
    counts = dict.fromkeys(buckets, 0)
    for v in values:
        key = td.MISSING if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)
        counts[key if key in reference else td.OTHER] += 1
    return buckets, [reference.get(b, 0.0) for b in buckets], td.proportions(np.array([counts[b] for b in buckets]))


def feature_drift(name: str, spec: dict, values) -> dict:
    """One row of the drift table: PSI, its reading and the before/after share of every bin."""
    if spec["type"] == "numeric":
        labels, ref, cur = _numeric_shares(spec, np.asarray(values, dtype=float))
    else:
        labels, ref, cur = _categorical_shares(spec, list(values))
    value = psi(ref, cur)
    return {"feature": name, "type": spec["type"], "psi": value, "reading": reading(value),
            "bins": [{"label": lab, "reference": r, "current": c} for lab, r, c in zip(labels, ref, cur)]}


def drift_table(reference: dict, current_features, scores: np.ndarray) -> list[dict]:
    """PSI for every input feature (columns of `current_features`) and for the model's score, most drifted first."""
    rows = [feature_drift(name, spec, current_features[name]) for name, spec in reference["features"].items()]
    rows.append(feature_drift(SCORE, reference["score"], scores))
    return sorted(rows, key=lambda r: r["psi"], reverse=True)

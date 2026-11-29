"""Performance metrics of a binary classifier: pure functions over numpy arrays (y = 1 for the positive class)."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import roc_auc_score


def confusion_counts(y: np.ndarray, pred: np.ndarray) -> dict[str, int]:
    return {"tp": int(np.sum((y == 1) & (pred == 1))), "fp": int(np.sum((y == 0) & (pred == 1))),
            "fn": int(np.sum((y == 1) & (pred == 0))), "tn": int(np.sum((y == 0) & (pred == 0)))}


def _safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def f1_score(tp: int, fp: int, fn: int) -> float:
    """F1 of the positive class: 2TP / (2TP + FP + FN). 0 when the class never occurs and is never predicted."""
    return _safe_div(2 * tp, 2 * tp + fp + fn)


def accuracy(c: dict[str, int]) -> float:
    return _safe_div(c["tp"] + c["tn"], c["tp"] + c["fp"] + c["fn"] + c["tn"])


def auc(y: np.ndarray, p: np.ndarray) -> float:
    """Area under the ROC curve; NaN when only one class is present (undefined)."""
    return float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else float("nan")


def point_metrics(y: np.ndarray, p: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    c = confusion_counts(y, pred)
    return {"auc": auc(y, p), "f1": f1_score(c["tp"], c["fp"], c["fn"]), "accuracy": accuracy(c)}


def confusion_matrix(y: np.ndarray, pred: np.ndarray, labels: list[str]) -> dict:
    """The frontend `ConfusionMatrix`: labels = [negative, positive]; counts[expected][predicted] with a last column for "no prediction"."""
    c = confusion_counts(y, pred)
    return {"labels": labels, "counts": [[c["tn"], c["fp"], 0], [c["fn"], c["tp"], 0]]}


def class_metrics(y: np.ndarray, pred: np.ndarray, labels: list[str]) -> list[dict]:
    """The frontend `ClassMetrics`, one row per class (labels = [negative, positive])."""
    c = confusion_counts(y, pred)
    pos = {"label": labels[1], "precision": _safe_div(c["tp"], c["tp"] + c["fp"]), "recall": _safe_div(c["tp"], c["tp"] + c["fn"]),
           "f1": f1_score(c["tp"], c["fp"], c["fn"]), "support": c["tp"] + c["fn"]}
    neg = {"label": labels[0], "precision": _safe_div(c["tn"], c["tn"] + c["fn"]), "recall": _safe_div(c["tn"], c["tn"] + c["fp"]),
           "f1": f1_score(c["tn"], c["fn"], c["fp"]), "support": c["tn"] + c["fp"]}
    return [neg, pos]

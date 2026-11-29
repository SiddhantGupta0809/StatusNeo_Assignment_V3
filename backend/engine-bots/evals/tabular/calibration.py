"""Calibration: do predicted probabilities match observed frequencies? Reliability bins, ECE and the Brier score (pure functions)."""
from __future__ import annotations

import numpy as np

BINS = 10  # equal-width probability bins


def _bin_index(p: np.ndarray, bins: int = BINS) -> np.ndarray:
    return np.minimum((p * bins).astype(int), bins - 1)  # p == 1.0 belongs to the last bin


def _bin_sums(y: np.ndarray, p: np.ndarray, bins: int = BINS) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    idx = _bin_index(p, bins)
    return (np.bincount(idx, minlength=bins), np.bincount(idx, weights=p, minlength=bins), np.bincount(idx, weights=y, minlength=bins))


def ece(y: np.ndarray, p: np.ndarray, bins: int = BINS) -> float:
    """Expected calibration error: the mean over bins of |observed rate - mean predicted|, weighted by the share of rows in the bin."""
    count, p_sum, y_sum = _bin_sums(y, p, bins)
    filled = count > 0
    return float(np.sum(np.abs(y_sum[filled] - p_sum[filled])) / len(y))  # = sum(n_b/N * |obs_b - pred_b|)


def brier(y: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean((p - y) ** 2))


def reliability_bins(y: np.ndarray, p: np.ndarray, bins: int = BINS) -> list[dict]:
    """One entry per bin (empty bins have count 0 and null means, never 0)."""
    count, p_sum, y_sum = _bin_sums(y, p, bins)
    return [{"lower": b / bins, "upper": (b + 1) / bins, "count": int(count[b]),
             "meanPredicted": float(p_sum[b] / count[b]) if count[b] else None,
             "observedRate": float(y_sum[b] / count[b]) if count[b] else None} for b in range(bins)]

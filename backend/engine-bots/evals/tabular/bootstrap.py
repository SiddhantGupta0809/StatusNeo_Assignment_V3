"""Percentile bootstrap: the SAME row resamples are reused for every statistic (seeded, so a re-run gives the same intervals)."""
from __future__ import annotations

from typing import Callable

import numpy as np

RESAMPLES = 1000
SEED = 42
ALPHA = 0.05  # 95% interval: the 2.5% and 97.5% percentiles


def bootstrap(n_rows: int, statistics: Callable[[np.ndarray], dict[str, float]], resamples: int = RESAMPLES, seed: int = SEED) -> dict[str, np.ndarray]:
    """`statistics(idx)` receives the row indices of one resample and returns {name: value}; NaN means "undefined for this resample".
    Returns {name: array of the values over all resamples}."""
    rng = np.random.default_rng(seed)
    collected: dict[str, list[float]] = {}
    for _ in range(resamples):
        for name, value in statistics(rng.integers(0, n_rows, size=n_rows)).items():
            collected.setdefault(name, []).append(float(value))
    return {name: np.array(values) for name, values in collected.items()}


def interval(values: np.ndarray) -> dict | None:
    """{lower, upper, n} from the defined (non-NaN) resamples; None when fewer than half of the resamples were defined."""
    defined = values[~np.isnan(values)]
    if len(defined) == 0 or len(defined) < len(values) / 2:
        return None
    lower, upper = np.percentile(defined, [100 * ALPHA / 2, 100 * (1 - ALPHA / 2)])
    return {"lower": float(lower), "upper": float(upper), "n": int(len(defined))}

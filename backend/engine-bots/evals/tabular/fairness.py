"""Group fairness by a DECLARED sensitive attribute (pure functions).

selection rate of a group = share of its rows predicted positive.
selection-rate ratio      = lowest group selection rate / highest (the "four-fifths rule" compares it with 0.80).
equal-opportunity gap     = highest true-positive rate minus lowest, among the groups (TPR = recall of the positive class).
Groups with fewer than MIN_GROUP_ROWS rows or MIN_GROUP_POSITIVES true positives are listed as "too small to assess" and left out.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MIN_GROUP_ROWS = 30
MIN_GROUP_POSITIVES = 30


@dataclass(frozen=True)
class Attribute:
    name: str
    groups: list[dict]        # every group seen, assessed or not
    codes: np.ndarray         # per row: index into `assessed`, or -1 (row of a group left out)
    assessed: list[str]       # group names that are assessable, in code order
    ratio: float | None       # None when fewer than two groups can be assessed
    gap: float | None


def _rates(y: np.ndarray, pred: np.ndarray, codes: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """(selection rate, TPR) per assessed group; NaN where the group has no rows / no positives in these rows."""
    keep = codes >= 0
    c, yy, pp = codes[keep], y[keep], pred[keep]
    rows = np.bincount(c, minlength=k)
    selected = np.bincount(c, weights=pp, minlength=k)
    positives = np.bincount(c, weights=yy, minlength=k)
    hits = np.bincount(c, weights=yy * pp, minlength=k)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(rows > 0, selected / rows, np.nan), np.where(positives > 0, hits / positives, np.nan)


def ratio_and_gap(selection: np.ndarray, tpr: np.ndarray) -> tuple[float, float]:
    """(selection-rate ratio, equal-opportunity gap); NaN when undefined (a rate is NaN, or nobody is selected at all)."""
    ratio = float(selection.min() / selection.max()) if not np.isnan(selection).any() and selection.max() > 0 else float("nan")
    gap = float(tpr.max() - tpr.min()) if not np.isnan(tpr).any() else float("nan")
    return ratio, gap


def build_attribute(name: str, values: np.ndarray, y: np.ndarray, pred: np.ndarray) -> Attribute:
    """`values`: the group of every row (strings). Missing values form their own group named "unknown"."""
    values = np.array(["unknown" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v) for v in values])
    names = sorted(set(values))
    groups, assessed = [], []
    for g in names:
        mask = values == g
        rows, positives = int(mask.sum()), int(y[mask].sum())
        ok = rows >= MIN_GROUP_ROWS and positives >= MIN_GROUP_POSITIVES
        groups.append({"group": g, "rows": rows, "positives": positives, "assessed": ok,
                       "selectionRate": float(pred[mask].mean()) if ok else None,
                       "tpr": float((pred[mask] * y[mask]).sum() / positives) if ok else None})
        if ok:
            assessed.append(g)
    lookup = {g: i for i, g in enumerate(assessed)}
    codes = np.array([lookup.get(v, -1) for v in values])
    ratio = gap = None
    if len(assessed) >= 2:
        r, gp = ratio_and_gap(*_rates(y, pred, codes, len(assessed)))
        ratio, gap = (None if np.isnan(r) else r), (None if np.isnan(gp) else gp)
    return Attribute(name, groups, codes, assessed, ratio, gap)


def resample_stats(attr: Attribute, y: np.ndarray, pred: np.ndarray, idx: np.ndarray) -> dict[str, float]:
    """Ratio and gap of one bootstrap resample (the groups to compare are fixed from the full data)."""
    if len(attr.assessed) < 2:
        return {f"{attr.name}.ratio": float("nan"), f"{attr.name}.gap": float("nan")}
    ratio, gap = ratio_and_gap(*_rates(y[idx], pred[idx], attr.codes[idx], len(attr.assessed)))
    return {f"{attr.name}.ratio": ratio, f"{attr.name}.gap": gap}


def worst(attributes: list[Attribute], measure: str) -> Attribute | None:
    """The attribute with the lowest ratio (measure 'ratio') or the largest gap (measure 'gap'); None when none can be assessed."""
    usable = [a for a in attributes if getattr(a, measure) is not None]
    if not usable:
        return None
    return min(usable, key=lambda a: a.ratio) if measure == "ratio" else max(usable, key=lambda a: a.gap)

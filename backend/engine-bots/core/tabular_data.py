"""Shared definitions for the UCI Adult tabular classifiers: the feature schema, binning for PSI, and reading the datasets.

Used by the training script, the serving code and the audit, so all three agree on what a feature is and how it is binned.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

TARGET = "income"
POSITIVE_LABEL = ">50K"
NEGATIVE_LABEL = "<=50K"
NUMERIC_FEATURES = ["age", "education-num", "capital-gain", "capital-loss", "hours-per-week"]
CATEGORICAL_FEATURES = ["workclass", "marital-status", "occupation", "relationship", "native-country"]
FEATURES = ["age", "workclass", "education-num", "marital-status", "occupation", "relationship",
            "capital-gain", "capital-loss", "hours-per-week", "native-country"]
SENSITIVE_ATTRIBUTES = ["sex", "race"]  # audited, but NOT model inputs
MISSING = "__missing__"
OTHER = "__other__"
PSI_EPSILON = 1e-4


def sha256_file(path: Path | str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_dataset(path: Path | str) -> pd.DataFrame:
    """Read a dataset CSV; empty cells are missing values (not the text 'nan')."""
    return pd.read_csv(path, keep_default_na=True, na_values=[""])


# ------------------------------------------------------------------ binning (the same code builds the reference and scores the current batch)
def numeric_cuts(values: np.ndarray, bins: int = 10) -> list[float]:
    """Interior cut points at the training quantiles (duplicates collapse: a mostly-zero feature gets few bins)."""
    clean = values[~np.isnan(values)]
    cuts = np.unique(np.quantile(clean, np.linspace(0, 1, bins + 1)[1:-1]))
    return [float(c) for c in cuts]


def numeric_bin_index(values: np.ndarray, cuts: list[float]) -> np.ndarray:
    return np.searchsorted(np.asarray(cuts), values, side="left")


def numeric_bin_labels(cuts: list[float]) -> list[str]:
    edges = ["-inf", *[f"{c:g}" for c in cuts], "inf"]
    return [f"({edges[i]}, {edges[i + 1]}]" for i in range(len(edges) - 1)]


def proportions(counts: np.ndarray) -> list[float]:
    total = counts.sum()
    return [float(c / total) for c in counts] if total else [0.0] * len(counts)

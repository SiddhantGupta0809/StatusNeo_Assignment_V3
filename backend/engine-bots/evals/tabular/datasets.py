"""The datasets an audit can use: the catalogue (ml_datasets/datasets.json), checksum verification and loading."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from core import tabular_data as td

ROOT = Path(__file__).resolve().parents[2] / "ml_datasets"


class DatasetError(ValueError):
    """A dataset is unknown, changed since the test set was written, or does not fit the audit."""


def catalogue(root: Path | None = None) -> list[dict]:
    """The entries of datasets.json (name, role, rows, sha256, declared sensitive attributes, columns, ...)."""
    path = (root or ROOT) / "datasets.json"
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def entry(name: str, root: Path | None = None) -> dict:
    for e in catalogue(root):
        if e["name"] == name:  # looked up by name only: a client never supplies a path
            return e
    raise DatasetError(f"Unknown dataset '{name}'.")


def load(name: str, expected_sha256: str, root: Path | None = None) -> tuple[dict, pd.DataFrame]:
    """The entry and its rows, after checking the file still has the checksum the test set recorded."""
    root = root or ROOT
    e = entry(name, root)
    actual = td.sha256_file(root / e["file"])
    if actual != e["sha256"] or actual != expected_sha256:
        raise DatasetError(f"Dataset '{name}' has changed since this test set was written (checksum {actual[:12]} instead of {expected_sha256[:12]}). "
                           "Open the test set, choose the dataset again and publish a new version.")
    return e, td.read_dataset(root / e["file"])


def resolve_case(case: dict, root: Path | None = None) -> tuple[dict, dict]:
    """Check a classifier case against the catalogue BEFORE a run is created. Returns (scoring entry, current entry)."""
    if not case.get("scoringDataset"):
        raise DatasetError("This classifier test set uses the old document format and cannot be run. Create a new classifier test set.")
    scoring = entry(str(case.get("scoringDataset", "")), root)
    current = entry(str(case.get("currentDataset", "")), root)
    if scoring["role"] != "scoring" or not scoring.get("labelled"):
        raise DatasetError(f"Dataset '{scoring['name']}' is not a labelled scoring dataset.")
    if current["role"] != "current":
        raise DatasetError(f"Dataset '{current['name']}' is not a current (drift) batch.")
    for label, e, key in (("scoring", scoring, "scoringChecksum"), ("current", current, "currentChecksum")):
        if case.get(key) != e["sha256"]:
            raise DatasetError(f"The {label} dataset '{e['name']}' has changed since this test set was written. Open the test set, choose it again and publish a new version.")
    unknown = sorted(set(case.get("sensitiveAttributes") or []) - set(scoring["sensitiveAttributes"]))
    if unknown:
        raise DatasetError(f"Dataset '{scoring['name']}' does not declare the sensitive attribute(s): {', '.join(unknown)}.")
    return scoring, current


def feature_columns(scoring: dict) -> list[str]:
    """What the model receives: every column except the label and the declared sensitive attributes."""
    return [c for c in scoring["columns"] if c != scoring["target"] and c not in scoring["sensitiveAttributes"]]

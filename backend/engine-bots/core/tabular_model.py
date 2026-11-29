"""Serve a trained tabular classifier: load it safely, validate raw feature rows strictly, predict probabilities.

A model file is only ever loaded from the repository, and only after its recorded library versions match the running ones and a
"golden" check (a few stored rows with their expected probabilities) reproduces. A pickle built under another scikit-learn version
must never silently give wrong scores.
"""
from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core import tabular_data as td

log = logging.getLogger("engine.tabular")
GOLDEN_TOLERANCE = 1e-6
MAX_BATCH_ROWS = 5000


class ClassifierError(RuntimeError):
    """A classifier cannot be loaded (bad config, missing file, version mismatch, golden check failed)."""


class RowError(ValueError):
    """A feature row is invalid. The message names the row and the problem."""


class ClassifierConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    display_name: str
    bot_name: str | None = None  # row in the bots table
    threshold: float = Field(0.5, gt=0.0, lt=1.0)
    sensitive_attributes: list[str] = []  # audited, NOT model inputs


@dataclass
class TabularModel:
    config: ClassifierConfig
    meta: dict
    pipeline: object

    @property
    def slug(self) -> str:
        return self.config.slug

    @property
    def labels(self) -> list[str]:
        return self.meta["labels"]

    @property
    def positive_label(self) -> str:
        return self.meta["positiveLabel"]

    @property
    def model_version(self) -> str:
        return f"{self.slug}@{self.meta['trainedAt']}"

    def public_schema(self) -> dict:
        """What a client needs to build a form and understand the model (no reference data, no golden rows)."""
        m = self.meta
        return {"slug": self.slug, "displayName": self.config.display_name, "task": m["task"], "labels": self.labels, "positiveLabel": self.positive_label,
                "threshold": self.config.threshold, "features": m["features"], "sensitiveAttributes": m["sensitiveAttributes"],
                "notModelInputs": m["notModelInputs"], "modelCard": m["modelCard"], "licence": m["licence"], "versions": m["versions"],
                "trainedAt": m["trainedAt"], "modelVersion": self.model_version, "trainingMetrics": m["trainingMetrics"]}

    # ------------------------------------------------------------------ validation
    def validate_rows(self, rows: list[dict]) -> pd.DataFrame:
        specs = {f["name"]: f for f in self.meta["features"]}
        frame = []
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                raise RowError(f"row {i}: each row must be an object of feature values")
            extra = sorted(set(row) - set(specs))
            if extra:
                hint = " (the model does not use sex or race: they are audited, not inputs)" if set(extra) & {"sex", "race"} else ""
                raise RowError(f"row {i}: unknown feature(s) {', '.join(extra)}{hint}")
            missing = sorted(set(specs) - set(row))
            if missing:
                raise RowError(f"row {i}: missing feature(s) {', '.join(missing)}")
            frame.append({name: self._check(i, specs[name], row[name]) for name in specs})
        return pd.DataFrame(frame, columns=list(specs))

    @staticmethod
    def _check(i: int, spec: dict, value):
        name = spec["name"]
        if value is None or (isinstance(value, float) and math.isnan(value)):
            if spec["nullable"]:
                return np.nan  # missing is NaN for every feature type: the imputer fills it, exactly as in training
            raise RowError(f"row {i}: {name} is required")
        if spec["type"] == "numeric":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise RowError(f"row {i}: {name} must be a finite number")
            if spec["integer"] and float(value) % 1 != 0:
                raise RowError(f"row {i}: {name} must be a whole number")
            if value < spec["min"] or value > spec["max"]:
                raise RowError(f"row {i}: {name} {value:g} is outside the range the model was trained on ({spec['min']:g} to {spec['max']:g})")
            return float(value)
        if not isinstance(value, str) or value not in spec["categories"]:
            raise RowError(f"row {i}: {name} {value!r} is not one of the categories the model knows")
        return value

    # ------------------------------------------------------------------ prediction
    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        """Probability of the positive class for each row."""
        return self.pipeline.predict_proba(frame)[:, 1]  # type: ignore[attr-defined]

    def label_for(self, probability: float) -> str:
        return self.positive_label if probability >= self.config.threshold else next(l for l in self.labels if l != self.positive_label)


# ---------------------------------------------------------------------- loading
def _major_minor(v: str) -> tuple[str, str]:
    parts = v.split(".")
    return parts[0], parts[1] if len(parts) > 1 else "0"


def check_versions(meta: dict) -> None:
    built = meta["versions"]
    if _major_minor(built["scikit-learn"]) != _major_minor(sklearn.__version__):
        raise ClassifierError(f"built with scikit-learn {built['scikit-learn']} but this Engine runs {sklearn.__version__}: "
                              "retrain with `python -m scripts.train_classifiers` under the deployed version")
    if _major_minor(built["numpy"])[0] != _major_minor(np.__version__)[0] or _major_minor(built["pandas"])[0] != _major_minor(pd.__version__)[0]:
        raise ClassifierError(f"built with numpy {built['numpy']} / pandas {built['pandas']} but this Engine runs numpy {np.__version__} / pandas {pd.__version__}: retrain it")


def load_classifier(folder: Path | str) -> TabularModel:
    folder = Path(folder)
    try:
        cfg = ClassifierConfig(**(yaml.safe_load((folder / "config.yaml").read_text(encoding="utf-8")) or {}))
        meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValidationError, yaml.YAMLError, json.JSONDecodeError) as exc:
        raise ClassifierError(f"{folder.name}: cannot read its config or metadata ({type(exc).__name__}: {str(exc)[:200]})") from exc
    if cfg.slug != folder.name:
        raise ClassifierError(f"{folder.name}: slug '{cfg.slug}' must match the folder name")
    check_versions(meta)
    try:
        model = TabularModel(cfg, meta, joblib.load(folder / "model.joblib"))  # trusted: lives in this repository
        golden = meta["golden"]
        got = model.predict_proba(model.validate_rows([g["features"] for g in golden]))
    except ClassifierError:
        raise
    except Exception as exc:  # noqa: BLE001 - a corrupt or incompatible pickle
        raise ClassifierError(f"{folder.name}: the model could not be loaded or run ({type(exc).__name__}: {str(exc)[:200]})") from exc
    expected = np.array([g["probability"] for g in golden])
    if not np.allclose(got, expected, atol=GOLDEN_TOLERANCE):
        raise ClassifierError(f"{folder.name}: the golden check failed (the model gives different probabilities than when it was trained): retrain it")
    return model


def discover_classifiers(root: Path | str) -> tuple[dict[str, TabularModel], dict[str, str]]:
    """({slug: model}, {slug: error}). A classifier that fails its self-check is NOT served and is reported."""
    root = Path(root)
    models: dict[str, TabularModel] = {}
    errors: dict[str, str] = {}
    for cfg in sorted(root.glob("*/config.yaml")) if root.is_dir() else []:
        slug = cfg.parent.name
        try:
            models[slug] = load_classifier(cfg.parent)
        except ClassifierError as exc:
            log.error("Classifier %s NOT loaded: %s", slug, exc)
            errors[slug] = str(exc)
    return models, errors

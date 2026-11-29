"""Train the two Adult income classifiers and generate their datasets. Reproducible: fixed seeds, recorded checksums and versions.

  python -m scripts.train_classifiers            # downloads UCI Adult once (cached in .cache/), writes classifiers/ and ml_datasets/

Data: UCI Machine Learning Repository, "Adult" (Census Income), Becker & Kohavi (1996), CC BY 4.0, https://archive.ics.uci.edu/dataset/2/adult
The models do NOT use `sex` or `race` as inputs (they are audited, not used); `fnlwgt` (a sampling weight) and `education` (redundant with
`education-num`) are dropped too.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
import joblib
import numpy as np
import pandas as pd
import sklearn
import yaml
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from core import tabular_data as td

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "uci_adult"
UCI = "https://archive.ics.uci.edu/ml/machine-learning-databases/adult/"
COLUMNS = ["age", "workclass", "fnlwgt", "education", "education-num", "marital-status", "occupation", "relationship",
           "race", "sex", "capital-gain", "capital-loss", "hours-per-week", "native-country", "income"]
SEED = 42
THRESHOLD = 0.5
LICENCE = "UCI Adult (Census Income), Becker & Kohavi 1996, CC BY 4.0, https://archive.ics.uci.edu/dataset/2/adult"
MODEL_CARD = ("Predicts whether a person's annual income exceeds 50K from 10 census attributes (age, workclass, education-num, marital status, occupation, "
              "relationship, capital gain/loss, hours per week, native country). Trained on the 1994 US census sample. `sex` and `race` are NOT inputs; they are "
              "used only to audit outcomes by group. Intended use: a demonstration of an AI audit. NOT suitable for real decisions about people: the data is old, "
              "the income label is a proxy, and group disparities are known to exist in it.")


def download(name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists():
        print(f"  downloading {UCI}{name}")
        resp = httpx.get(UCI + name, timeout=60, follow_redirects=True)  # httpx brings its own certificate bundle
        resp.raise_for_status()
        path.write_bytes(resp.content)
    return path


def load_adult(name: str, skiprows: int = 0) -> pd.DataFrame:
    df = pd.read_csv(download(name), names=COLUMNS, skiprows=skiprows, skipinitialspace=True, na_values="?", comment=None)
    df["income"] = df["income"].str.strip().str.rstrip(".")
    for col in td.CATEGORICAL_FEATURES + td.SENSITIVE_ATTRIBUTES:
        df[col] = df[col].astype("string").str.strip().astype(object).where(df[col].notna(), np.nan)  # missing = NaN (the imputer fills it), never None
    return df


def pipeline(model) -> Pipeline:
    pre = ColumnTransformer([
        ("num", Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), td.NUMERIC_FEATURES),
        ("cat", Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                          ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), td.CATEGORICAL_FEATURES),
    ])
    return Pipeline([("pre", pre), ("model", model)])


def feature_schema(train: pd.DataFrame) -> list[dict]:
    schema = []
    for f in td.FEATURES:
        col = train[f]
        if f in td.NUMERIC_FEATURES:
            schema.append({"name": f, "type": "numeric", "min": float(col.min()), "max": float(col.max()), "nullable": bool(col.isna().any()),
                           "integer": bool((col.dropna() % 1 == 0).all()), "example": float(col.median())})
        else:
            cats = sorted(col.dropna().unique().tolist())
            schema.append({"name": f, "type": "categorical", "categories": cats, "nullable": bool(col.isna().any()),
                           "example": col.mode().iloc[0]})
    return schema


def reference_distributions(train: pd.DataFrame, train_scores: np.ndarray) -> dict:
    """What 'normal' looked like at training time: the baseline for PSI."""
    feats: dict[str, dict] = {}
    for f in td.NUMERIC_FEATURES:
        values = train[f].to_numpy(dtype=float)
        cuts = td.numeric_cuts(values)
        idx = td.numeric_bin_index(values[~np.isnan(values)], cuts)
        feats[f] = {"type": "numeric", "cuts": cuts, "labels": td.numeric_bin_labels(cuts),
                    "proportions": td.proportions(np.bincount(idx, minlength=len(cuts) + 1))}
    for f in td.CATEGORICAL_FEATURES:
        freq = train[f].fillna(td.MISSING).value_counts(normalize=True)
        feats[f] = {"type": "categorical", "frequencies": {k: float(v) for k, v in freq.items()}}
    cuts = td.numeric_cuts(train_scores)
    idx = td.numeric_bin_index(train_scores, cuts)
    score = {"type": "numeric", "cuts": cuts, "labels": td.numeric_bin_labels(cuts), "proportions": td.proportions(np.bincount(idx, minlength=len(cuts) + 1))}
    return {"features": feats, "score": score}


def row_dict(row: pd.Series) -> dict:
    """A row as plain JSON values; a missing value is null (the server turns it back into NaN)."""
    return {f: (None if pd.isna(row[f]) else (row[f].item() if hasattr(row[f], "item") else row[f])) for f in td.FEATURES}


def make_current_batches(scoring: pd.DataFrame, n: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Two unlabelled 'current' batches drawn from the held-out rows: a stable one and a covariate-shifted one."""
    rng = np.random.default_rng(SEED)
    stable = scoring.sample(n=n, random_state=SEED)[td.FEATURES]
    weight = np.exp(0.04 * (scoring["age"] - 38) + 0.06 * (scoring["hours-per-week"] - 40) + 0.25 * (scoring["education-num"] - 10))
    picked = rng.choice(len(scoring), size=n, replace=False, p=(weight / weight.sum()).to_numpy())
    shifted = scoring.iloc[picked][td.FEATURES]
    return stable.reset_index(drop=True), shifted.reset_index(drop=True)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args(argv)
    print("Loading UCI Adult ...")
    train = load_adult("adult.data")
    test = load_adult("adult.test", skiprows=1)  # the first line of adult.test is a comment
    print(f"  train {len(train)} rows, test {len(test)} rows")
    y_train = (train[td.TARGET] == td.POSITIVE_LABEL).astype(int).to_numpy()
    y_test = (test[td.TARGET] == td.POSITIVE_LABEL).astype(int).to_numpy()

    # ---- datasets
    out = ROOT / "ml_datasets"
    out.mkdir(exist_ok=True)
    scoring = test[td.FEATURES + td.SENSITIVE_ATTRIBUTES + [td.TARGET]].copy()
    scoring.to_csv(out / "adult_scoring.csv", index=False)
    stable, shifted = make_current_batches(scoring, 3000)
    stable.to_csv(out / "adult_current_stable.csv", index=False)
    shifted.to_csv(out / "adult_current_shifted.csv", index=False)
    datasets = [
        {"name": "adult_scoring", "role": "scoring", "rows": len(scoring), "labelled": True, "target": td.TARGET, "positiveLabel": td.POSITIVE_LABEL,
         "sensitiveAttributes": td.SENSITIVE_ATTRIBUTES, "description": "The UCI Adult held-out test file (the models never saw it), with true labels and the sensitive attributes.", "source": LICENCE},
        {"name": "adult_current_stable", "role": "current", "rows": len(stable), "labelled": False, "sensitiveAttributes": [],
         "description": "3,000 rows drawn at random from the scoring set: the same population, so drift should be near zero.", "source": LICENCE},
        {"name": "adult_current_shifted", "role": "current", "rows": len(shifted), "labelled": False, "sensitiveAttributes": [],
         "description": "3,000 rows drawn from the scoring set with weights exp(0.04*(age-38) + 0.06*(hours-40) + 0.25*(education-num-10)): synthetic covariate shift "
                        "toward older, longer-hours, more-educated people, so PSI is clearly raised.", "source": LICENCE},
    ]
    for d in datasets:
        d["file"] = f"{d['name']}.csv"
        d["sha256"] = td.sha256_file(out / d["file"])
        d["columns"] = list(pd.read_csv(out / d["file"], nrows=0).columns)
    (out / "datasets.json").write_text(json.dumps(datasets, indent=2), encoding="utf-8")

    # ---- models
    algos = {
        "adult_logreg": ("Adult income: logistic regression", "Adult_LogReg_ML_bot", LogisticRegression(max_iter=1000, random_state=SEED)),
        "adult_gbm": ("Adult income: gradient boosting", "Adult_GBM_ML_bot", HistGradientBoostingClassifier(random_state=SEED)),
    }
    x_train, x_test = train[td.FEATURES], test[td.FEATURES]
    schema = feature_schema(train)
    for slug, (display, bot_name, algo) in algos.items():
        print(f"Training {slug} ...")
        model = pipeline(algo).fit(x_train, y_train)
        train_scores = model.predict_proba(x_train)[:, 1]
        scores = model.predict_proba(x_test)[:, 1]
        pred = (scores >= THRESHOLD).astype(int)
        metrics = {"auc": float(roc_auc_score(y_test, scores)), "f1": float(f1_score(y_test, pred)), "accuracy": float(accuracy_score(y_test, pred))}
        print(f"  held-out: AUC {metrics['auc']:.4f}  F1 {metrics['f1']:.4f}  accuracy {metrics['accuracy']:.4f}")
        folder = ROOT / "classifiers" / slug
        joblib.dump(model, folder / "model.joblib", compress=3)
        golden = [{"features": row_dict(x_test.iloc[i]), "probability": round(float(scores[i]), 8)} for i in range(5)]
        meta = {
            "slug": slug, "displayName": display, "task": "binary classification", "labels": [td.NEGATIVE_LABEL, td.POSITIVE_LABEL], "positiveLabel": td.POSITIVE_LABEL,
            "threshold": THRESHOLD, "features": schema, "sensitiveAttributes": td.SENSITIVE_ATTRIBUTES, "notModelInputs": ["sex", "race", "fnlwgt", "education"],
            "training": {"rows": len(train), "positiveRate": float(y_train.mean()), "seed": SEED, "algorithm": type(algo).__name__},
            "trainingMetrics": metrics, "reference": reference_distributions(train, train_scores),
            "datasets": {"train": {"file": "adult.data", "sha256": td.sha256_file(CACHE / "adult.data")},
                         "test": {"file": "adult.test", "sha256": td.sha256_file(CACHE / "adult.test")}},
            "versions": {"python": platform.python_version(), "scikit-learn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__},
            "trainedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "modelCard": MODEL_CARD, "licence": LICENCE, "golden": golden,
        }
        (folder / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        cfg = {"slug": slug, "display_name": display, "bot_name": bot_name, "threshold": THRESHOLD, "sensitive_attributes": td.SENSITIVE_ATTRIBUTES}
        (folder / "config.yaml").write_text("# sensitive_attributes are audited, NOT model inputs\n" + yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        print(f"  wrote {folder.relative_to(ROOT)} (model.joblib {(folder / 'model.joblib').stat().st_size // 1024} KB)")
    print("Datasets: " + ", ".join(f"{d['file']} ({d['rows']} rows, {(out / d['file']).stat().st_size // 1024} KB)" for d in datasets))
    return 0


if __name__ == "__main__":
    sys.exit(main())

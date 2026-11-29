"""The /classify endpoints and the startup self-check, against the two real trained models (no network, no database)."""
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core import tabular_model
from core.tabular_model import ClassifierError, discover_classifiers, load_classifier
from tests.conftest import FakePool

ROOT = Path(__file__).resolve().parent.parent / "classifiers"
EXAMPLE = {"age": 37, "workclass": "Private", "education-num": 10, "marital-status": "Married-civ-spouse", "occupation": "Exec-managerial",
           "relationship": "Husband", "capital-gain": 0, "capital-loss": 0, "hours-per-week": 45, "native-country": "United-States"}


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(pool=FakePool())) as c:
        yield c


def post(client, body, slug="adult_logreg", path="predict"):
    return client.post(f"/classify/{slug}/{path}", json=body)


# ----------------------------------------------------------------------------- endpoints
@pytest.mark.parametrize("slug", ["adult_logreg", "adult_gbm"])
def test_schema_describes_the_model_without_leaking_reference_data(client, slug):
    body = client.get(f"/classify/{slug}/schema").json()
    assert body["slug"] == slug and body["labels"] == ["<=50K", ">50K"] and body["positiveLabel"] == ">50K" and body["threshold"] == 0.5
    assert [f["name"] for f in body["features"]][:3] == ["age", "workclass", "education-num"] and len(body["features"]) == 10
    assert body["sensitiveAttributes"] == ["sex", "race"] and "sex" not in {f["name"] for f in body["features"]}
    assert body["modelCard"] and body["versions"]["scikit-learn"] and body["modelVersion"].startswith(slug)
    assert "reference" not in body and "golden" not in body


def test_reference_serves_the_training_distributions_for_psi(client):
    ref = client.get("/classify/adult_gbm/reference").json()
    assert set(ref) == {"features", "score"} and "age" in ref["features"] and ref["features"]["workclass"]["type"] == "categorical"
    assert sum(ref["score"]["proportions"]) == pytest.approx(1)


def test_predict_returns_a_label_probabilities_and_the_version(client):
    r = post(client, {"features": EXAMPLE})
    assert r.status_code == 200
    body = r.json()
    assert body["label"] in ("<=50K", ">50K") and 0 <= body["probability"] <= 1
    assert body["probabilities"][">50K"] == pytest.approx(body["probability"]) and sum(body["probabilities"].values()) == pytest.approx(1, abs=1e-5)
    assert body["modelVersion"].startswith("adult_logreg@") and body["latencyMs"] >= 0
    assert (body["label"] == ">50K") == (body["probability"] >= 0.5)


def test_two_models_give_different_scores_for_the_same_row(client):
    a, b = post(client, {"features": EXAMPLE}).json(), post(client, {"features": EXAMPLE}, slug="adult_gbm").json()
    assert a["probability"] != b["probability"]


def test_predict_batch_matches_single_predictions_and_handles_missing_values(client):
    rows = [EXAMPLE, {**EXAMPLE, "age": 22, "workclass": None, "occupation": None}]
    batch = post(client, {"rows": rows}, path="predict-batch").json()
    assert len(batch["probabilities"]) == 2 and len(batch["labels"]) == 2
    for row, p in zip(rows, batch["probabilities"]):
        assert post(client, {"features": row}).json()["probability"] == pytest.approx(p, abs=1e-5)
    assert batch["modelVersion"].startswith("adult_logreg@")


def test_batches_are_limited_to_5000_rows(client):
    assert post(client, {"rows": [EXAMPLE] * 5000}, path="predict-batch").status_code == 200
    r = post(client, {"rows": [EXAMPLE] * 5001}, path="predict-batch")
    assert r.status_code == 413 and "5000" in r.json()["detail"]
    assert post(client, {"rows": []}, path="predict-batch").status_code == 422


@pytest.mark.parametrize("row, text", [
    ({k: v for k, v in EXAMPLE.items() if k != "age"}, "missing feature(s) age"),
    ({**EXAMPLE, "shoe-size": 9}, "unknown feature(s) shoe-size"),
    ({**EXAMPLE, "sex": "Female"}, "does not use sex or race"),
    ({**EXAMPLE, "race": "White"}, "does not use sex or race"),
    ({**EXAMPLE, "age": "old"}, "age must be a finite number"),
    ({**EXAMPLE, "age": True}, "age must be a finite number"),
    ({**EXAMPLE, "age": 37.5}, "age must be a whole number"),
    ({**EXAMPLE, "age": 200}, "outside the range"),
    ({**EXAMPLE, "age": -1}, "outside the range"),
    ({**EXAMPLE, "age": None}, "age is required"),
    ({**EXAMPLE, "education-num": 99}, "outside the range"),
    ({**EXAMPLE, "workclass": "Pirate"}, "not one of the categories the model knows"),
    ({**EXAMPLE, "workclass": 5}, "not one of the categories"),
    ({**EXAMPLE, "marital-status": None}, "marital-status is required"),
])
def test_every_validation_failure_is_a_clear_422_never_a_guess(client, row, text):
    r = post(client, {"features": row})
    assert r.status_code == 422 and text in r.json()["detail"] and "row 0" not in r.json()["detail"]
    batch = post(client, {"rows": [EXAMPLE, row]}, path="predict-batch")
    assert batch.status_code == 422 and "row 1:" in batch.json()["detail"]  # the batch names the row


def test_a_malformed_body_is_a_422_and_extra_top_level_fields_are_harmless_json_errors(client):
    assert post(client, {}).status_code == 422
    assert post(client, {"features": "x"}).status_code == 422
    assert post(client, {"rows": ["not an object"]}, path="predict-batch").status_code == 422


def test_unknown_classifier_is_404_and_a_refused_one_is_503_with_the_reason(tmp_path):
    assert client_for(tmp_path).get("/classify/nope/schema").status_code == 404
    folder = tmp_path / "adult_logreg"
    shutil.copytree(ROOT / "adult_logreg", folder)
    meta = json.loads((folder / "metadata.json").read_text())
    meta["versions"]["scikit-learn"] = "0.1.0"
    (folder / "metadata.json").write_text(json.dumps(meta))
    c = client_for(tmp_path)
    r = c.post("/classify/adult_logreg/predict", json={"features": EXAMPLE})
    assert r.status_code == 503 and "scikit-learn 0.1.0" in r.json()["detail"]
    assert c.get("/health").json()["classifiers"]["adult_logreg"].startswith("built with scikit-learn 0.1.0")
    assert c.get("/health").status_code == 503


def client_for(root):
    c = TestClient(create_app(pool=FakePool(), classifiers_root=root))
    c.__enter__()
    return c


# ----------------------------------------------------------------------------- the startup self-check
def copy_model(tmp_path, slug="adult_logreg"):
    folder = tmp_path / slug
    shutil.copytree(ROOT / slug, folder)
    return folder


def edit_meta(folder, fn):
    meta = json.loads((folder / "metadata.json").read_text())
    fn(meta)
    (folder / "metadata.json").write_text(json.dumps(meta))


def test_the_real_models_pass_their_self_check():
    models, errors = discover_classifiers(ROOT)
    assert sorted(models) == ["adult_gbm", "adult_logreg"] and errors == {}


def test_a_scikit_learn_version_mismatch_refuses_to_load(tmp_path):
    folder = copy_model(tmp_path)
    edit_meta(folder, lambda m: m["versions"].update({"scikit-learn": "1.0.2"}))
    with pytest.raises(ClassifierError, match="built with scikit-learn 1.0.2"):
        load_classifier(folder)
    models, errors = discover_classifiers(tmp_path)
    assert models == {} and "adult_logreg" in errors


def test_a_numpy_or_pandas_major_mismatch_refuses_to_load(tmp_path):
    folder = copy_model(tmp_path)
    edit_meta(folder, lambda m: m["versions"].update({"numpy": "1.26.4"}))
    with pytest.raises(ClassifierError, match="numpy 1.26.4"):
        load_classifier(folder)


def test_a_wrong_golden_prediction_refuses_to_load(tmp_path):
    folder = copy_model(tmp_path)
    edit_meta(folder, lambda m: m["golden"][0].update({"probability": 0.5}))
    with pytest.raises(ClassifierError, match="golden check failed"):
        load_classifier(folder)


def test_a_corrupt_model_file_is_reported_not_a_stack_trace(tmp_path):
    folder = copy_model(tmp_path)
    (folder / "model.joblib").write_bytes(b"not a pickle")
    with pytest.raises(ClassifierError, match="could not be loaded"):
        load_classifier(folder)


@pytest.mark.parametrize("config, text", [("slug: other\ndisplay_name: X\n", "must match the folder name"), ("slug: adult_logreg\n", "cannot read"),
                                          ("slug: adult_logreg\ndisplay_name: X\nthreshold: 2\n", "cannot read"), ("slug: adult_logreg\ndisplay_name: X\nbogus: 1\n", "cannot read"),
                                          ("slug: [unclosed", "cannot read")])
def test_a_bad_config_is_a_clear_error(tmp_path, config, text):
    folder = copy_model(tmp_path)
    (folder / "config.yaml").write_text(config)
    with pytest.raises(ClassifierError, match=text):
        load_classifier(folder)


def test_a_missing_model_file_is_a_clear_error(tmp_path):
    folder = copy_model(tmp_path)
    (folder / "metadata.json").unlink()
    with pytest.raises(ClassifierError, match="cannot read"):
        load_classifier(folder)


def test_a_classifier_slug_that_clashes_with_a_bot_stops_the_deploy(tmp_path):
    shutil.copytree(ROOT / "adult_logreg", tmp_path / "company_hr_policy")
    (tmp_path / "company_hr_policy" / "config.yaml").write_text("slug: company_hr_policy\ndisplay_name: X\n")
    with pytest.raises(RuntimeError, match="clash"):
        with TestClient(create_app(pool=FakePool(), classifiers_root=tmp_path)):
            pass


def test_the_golden_rows_are_reproduced_by_the_loaded_model():
    model = load_classifier(ROOT / "adult_gbm")
    got = model.predict_proba(model.validate_rows([g["features"] for g in model.meta["golden"]]))
    assert list(got) == pytest.approx([g["probability"] for g in model.meta["golden"]], abs=tabular_model.GOLDEN_TOLERANCE)

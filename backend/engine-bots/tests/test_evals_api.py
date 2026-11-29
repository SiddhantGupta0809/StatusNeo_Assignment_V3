"""The /evals endpoints and /ask includeContext, with every outside service mocked."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core.settings import Settings
from evals import generate as generate_mod
from evals import runner, store
from tests.conftest import FakePool, make_hit

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"
SET_ID = str(uuid.uuid4())
OK_SETTINGS = Settings(OPENAI_API_KEY="sk", LANGSMITH_API_KEY="ls", _env_file=None)


@pytest.fixture
def api(monkeypatch):
    state = {"ts": {"test_set_id": uuid.UUID(SET_ID), "status": "draft", "bot_type": "rag", "cases": []},
             "appended": None, "started": []}
    monkeypatch.setattr("app.routers.evals.get_settings", lambda: OK_SETTINGS)
    monkeypatch.setattr(store, "get_test_set", lambda conn, sid: state["ts"] if str(sid) == SET_ID else None)
    monkeypatch.setattr(store, "append_generated_cases",
                        lambda conn, sid, payloads, doc: state.update(appended=(payloads, doc)))
    monkeypatch.setattr(generate_mod, "generate_cases",
                        lambda path, name, count, llm: generate_mod.Generated(
                            [{"question": "q", "expectedAnswer": "a", "expectedSources": [{"document": name, "page": 7}]}] * 2, 2, 0))
    monkeypatch.setattr("evals.services.make_generator_llm", lambda s: (lambda a, b: {}))
    with TestClient(create_app(pool=FakePool()), raise_server_exceptions=False) as client:
        yield client, state


def gen(client, set_id=SET_ID, data=PDF, name="Handbook.pdf", count=10, ctype="application/pdf"):
    return client.post(f"/evals/test-sets/{set_id}/generate", files={"file": (name, data, ctype)}, data={"count": str(count)})


def test_generate_saves_unreviewed_cases_into_a_draft_set(api):
    client, state = api
    res = gen(client)
    assert res.status_code == 200 and res.json() == {"added": 2, "inScope": 2, "outOfScope": 0}
    payloads, doc = state["appended"]
    assert doc == "Handbook.pdf" and len(payloads) == 2


def test_generate_rejects_bad_uploads(api, monkeypatch):
    client, _ = api
    assert gen(client, data=b"hello", name="notes.txt").status_code == 400
    assert gen(client, data=b"not a pdf at all", name="fake.pdf").status_code == 400  # wrong magic bytes
    monkeypatch.setattr("app.routers.evals.MAX_PDF_BYTES", 10)
    assert gen(client).status_code == 413


@pytest.mark.parametrize("count", [0, 51, -3])
def test_generate_validates_the_count(api, count):
    client, _ = api
    assert gen(client, count=count).status_code == 422


def test_generate_only_into_a_draft_rag_set(api):
    client, state = api
    assert gen(client, set_id=str(uuid.uuid4())).status_code == 404
    assert gen(client, set_id="nope").status_code == 404
    state["ts"]["status"] = "published"
    assert gen(client).status_code == 409
    state["ts"].update(status="draft", bot_type="classifier")
    assert gen(client).status_code == 400
    assert state["appended"] is None


def test_generate_failure_is_a_clean_502(api, monkeypatch):
    client, _ = api
    from core.embeddings import ProviderError

    def boom(*a, **k):
        raise ProviderError("The model could not generate any test cases from this PDF.")
    monkeypatch.setattr(generate_mod, "generate_cases", boom)
    res = gen(client)
    assert res.status_code == 502 and "could not generate" in res.json()["detail"]


def test_start_run_returns_202_and_the_run_name(api, monkeypatch):
    client, state = api
    monkeypatch.setattr(runner, "start_run", lambda *a, **k: ("rid-1", "RAG_Bot_20261128_100000"))
    res = client.post("/evals/runs", json={"botId": "1", "testSetId": SET_ID})
    assert res.status_code == 202 and res.json() == {"runId": "rid-1", "name": "RAG_Bot_20261128_100000"}


def test_start_run_maps_validation_errors_to_http_errors(api, monkeypatch):
    client, _ = api

    def reject(*a, **k):
        raise runner.RunRequestError(409, "Only published test sets can be run.")
    monkeypatch.setattr(runner, "start_run", reject)
    res = client.post("/evals/runs", json={"botId": "1", "testSetId": SET_ID})
    assert res.status_code == 409 and res.json() == {"detail": "Only published test sets can be run."}
    assert client.post("/evals/runs", json={"botId": "", "testSetId": SET_ID}).status_code == 422
    assert client.post("/evals/runs", json={}).status_code == 422


def test_ask_returns_context_only_when_asked(client, rec):
    rec.hits = [make_hit(1, 0.82), make_hit(2, 0.7, section_id=11, content="Carry forward 10 days.", page=15)]
    plain = client.post("/rag/company_hr_policy/ask", json={"message": "How many sick leave days?"}).json()
    assert "retrieved" not in plain or plain["retrieved"] is None
    assert "context" not in plain or plain["context"] is None

    full = client.post("/rag/company_hr_policy/ask", json={"message": "How many sick leave days?", "includeContext": True}).json()
    assert [r["chunkId"] for r in full["retrieved"]] == [1, 2]
    assert full["retrieved"][0] == {"chunkId": 1, "page": 14, "pageEnd": 14, "similarity": 0.82,
                                    "sectionPath": "Leave Policy (POL-HR-003) > Policy Details and Rules",
                                    "text": "You get 12 sick days per year."}
    assert full["context"][0] == {"n": 1, "chunkId": 1, "document": "Company_Policy_Handbook_v1.0.pdf", "page": 14, "policyId": "POL-HR-003",
                                  "section": "Leave Policy (POL-HR-003) > Policy Details and Rules", "text": "You get 12 sick days per year."}
    assert [c["n"] for c in full["context"]] == [1, 2]


def test_a_refused_ask_still_returns_the_retrieved_candidates(client, rec):
    rec.hits = [make_hit(1, 0.1)]
    body = client.post("/rag/company_hr_policy/ask", json={"message": "weather?", "includeContext": True}).json()
    assert body["refused"] is True and body["context"] == [] and body["retrieved"][0]["similarity"] == 0.1


def test_the_dataset_catalogue_is_listed_for_the_editor_without_file_names(api):
    client, _ = api
    res = client.get("/evals/datasets")
    assert res.status_code == 200
    by = {d["name"]: d for d in res.json()}
    assert {"adult_scoring", "adult_current_stable", "adult_current_shifted"} <= set(by)
    scoring = by["adult_scoring"]
    assert scoring["role"] == "scoring" and scoring["rows"] == 16281 and len(scoring["sha256"]) == 64
    assert scoring["sensitiveAttributes"] == ["sex", "race"] and "income" in scoring["columns"]
    assert all("file" not in d for d in by.values()) and by["adult_current_stable"]["sensitiveAttributes"] == []

"""Test set lifecycle and the rules the server enforces."""
import hashlib
import json

import pytest

DATASET_CASE = {
    "botType": "classifier", "scoringDataset": "adult_scoring", "scoringChecksum": "a" * 64, "currentDataset": "adult_current_shifted",
    "currentChecksum": "b" * 64, "sensitiveAttributes": ["sex", "race"], "notes": "demo",
}

RAG_CASE = {
    "botType": "rag", "question": "How many sick days?", "expectedAnswer": "12 days per year.",
    "expectedSources": [{"document": "Handbook.pdf", "page": 14}],
}


def make_set(client, name="HR set", bot_type="rag"):
    res = client.post("/api/v1/test-sets", json={"name": name, "botType": bot_type})
    assert res.status_code == 201, res.text
    return res.json()


def add_case(client, set_id, **over):
    res = client.post(f"/api/v1/test-sets/{set_id}/cases", json={**RAG_CASE, **over})
    assert res.status_code == 201, res.text
    return res.json()


def test_create_returns_an_empty_draft(client):
    ts = make_set(client)
    assert ts["status"] == "draft" and ts["version"] == 1 and ts["cases"] == []
    assert ts["checksum"] == "" and ts["caseCount"] == 0 and ts["botType"] == "rag"


def test_names_are_unique_per_bot_type_and_must_not_be_blank(client):
    make_set(client)
    assert client.post("/api/v1/test-sets", json={"name": "HR set", "botType": "rag"}).status_code == 409
    assert client.post("/api/v1/test-sets", json={"name": "HR set", "botType": "classifier"}).status_code == 201
    assert client.post("/api/v1/test-sets", json={"name": "   ", "botType": "rag"}).status_code == 422
    assert client.post("/api/v1/test-sets", json={"name": "x", "botType": "nope"}).status_code == 422


def test_human_cases_start_reviewed_and_llm_cases_do_not(client):
    ts = make_set(client)
    human = add_case(client, ts["id"])
    llm = add_case(client, ts["id"], origin="llm", question="Other?")
    assert human["reviewed"] is True and human["origin"] == "human"
    assert llm["reviewed"] is False and llm["origin"] == "llm"
    got = client.get(f"/api/v1/test-sets/{ts['id']}").json()
    assert got["caseCount"] == 2 and got["reviewedCount"] == 1
    assert [c["question"] for c in got["cases"]] == ["How many sick days?", "Other?"]  # insertion order
    assert got["cases"][0]["expectedSources"] == [{"document": "Handbook.pdf", "page": 14}]


def test_case_must_match_the_set_bot_type_and_be_valid(client):
    ts = make_set(client)
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases", json=DATASET_CASE).status_code == 422  # a classifier case in a RAG set
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases", json={**RAG_CASE, "question": "x" * 2001}).status_code == 422
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases", json={"question": "no botType"}).status_code == 422
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases",
                       json={**RAG_CASE, "expectedSources": [{"document": "a", "page": 0}]}).status_code == 422


def test_update_review_and_delete_a_case(client):
    ts = make_set(client)
    case = add_case(client, ts["id"], origin="llm")
    other = add_case(client, ts["id"], question="Second?")
    url = f"/api/v1/test-sets/{ts['id']}/cases/{case['id']}"
    res = client.put(url, json={**RAG_CASE, "question": "Edited?", "origin": "llm"})
    assert res.status_code == 200 and res.json()["question"] == "Edited?" and res.json()["reviewed"] is False
    assert client.post(url + "/review").json()["reviewed"] is True
    assert client.delete(url).status_code == 204
    left = client.get(f"/api/v1/test-sets/{ts['id']}").json()["cases"]
    assert [c["id"] for c in left] == [other["id"]]
    assert client.delete(url).status_code == 404
    assert client.put("/api/v1/test-sets/not-a-uuid/cases/x", json=RAG_CASE).status_code == 404


def test_publish_needs_cases_and_every_case_reviewed(client):
    ts = make_set(client)
    assert client.post(f"/api/v1/test-sets/{ts['id']}/publish").status_code == 409  # empty
    case = add_case(client, ts["id"], origin="llm")
    res = client.post(f"/api/v1/test-sets/{ts['id']}/publish")
    assert res.status_code == 409 and "1 case still need review" in res.json()["detail"]
    client.post(f"/api/v1/test-sets/{ts['id']}/cases/{case['id']}/review")
    res = client.post(f"/api/v1/test-sets/{ts['id']}/publish")
    assert res.status_code == 200 and res.json()["status"] == "published"


def test_the_source_passage_is_stored_with_the_case_and_is_part_of_the_checksum(client):
    ts = make_set(client)
    case = add_case(client, ts["id"], expectedContext="Casual Leave needs 1 working day of notice.")
    assert case["expectedContext"] == "Casual Leave needs 1 working day of notice."
    got = client.get(f"/api/v1/test-sets/{ts['id']}").json()["cases"][0]
    assert got["expectedContext"].startswith("Casual Leave")
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases", json={**RAG_CASE, "expectedContext": "x" * 6001}).status_code == 422
    first = client.post(f"/api/v1/test-sets/{ts['id']}/publish").json()["checksum"]
    other = make_set(client, "Other")
    add_case(client, other["id"])
    assert client.post(f"/api/v1/test-sets/{other['id']}/publish").json()["checksum"] != first


def test_a_blank_draft_case_is_allowed_but_blocks_publishing(client):
    ts = make_set(client)
    blank = add_case(client, ts["id"], question="", expectedAnswer="", expectedSources=[{"document": "", "page": 1}])
    assert blank["question"] == "" and blank["reviewed"] is True
    res = client.post(f"/api/v1/test-sets/{ts['id']}/publish")
    assert res.status_code == 409 and "1 case is incomplete" in res.json()["detail"]
    client.put(f"/api/v1/test-sets/{ts['id']}/cases/{blank['id']}", json=RAG_CASE)
    assert client.post(f"/api/v1/test-sets/{ts['id']}/publish").status_code == 200


def test_out_of_scope_cases_need_no_sources_to_publish(client):
    ts = make_set(client)
    add_case(client, ts["id"], expectedSources=[], expectedAnswer="Should refuse.")
    assert client.post(f"/api/v1/test-sets/{ts['id']}/publish").status_code == 200


def test_publish_stores_a_real_sha256_of_the_cases(client):
    ts = make_set(client)
    add_case(client, ts["id"])
    published = client.post(f"/api/v1/test-sets/{ts['id']}/publish").json()
    payload = {**{k: v for k, v in RAG_CASE.items() if k != "botType"}, "expectedContext": ""}
    expected = hashlib.sha256(json.dumps([payload], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    assert published["checksum"] == expected and len(expected) == 64


def test_a_published_set_is_locked(client):
    ts = make_set(client)
    case = add_case(client, ts["id"])
    client.post(f"/api/v1/test-sets/{ts['id']}/publish")
    base = f"/api/v1/test-sets/{ts['id']}"
    assert client.post(base + "/cases", json=RAG_CASE).status_code == 409
    assert client.put(f"{base}/cases/{case['id']}", json=RAG_CASE).status_code == 409
    assert client.delete(f"{base}/cases/{case['id']}").status_code == 409
    assert client.post(f"{base}/cases/{case['id']}/review").status_code == 409
    assert client.post(base + "/publish").status_code == 409


def test_new_version_copies_a_published_set_into_an_editable_draft(client):
    ts = make_set(client)
    add_case(client, ts["id"])
    client.post(f"/api/v1/test-sets/{ts['id']}/publish")
    v2 = client.post(f"/api/v1/test-sets/{ts['id']}/versions")
    assert v2.status_code == 201
    body = v2.json()
    assert body["version"] == 2 and body["status"] == "draft" and body["caseCount"] == 1 and body["checksum"] == ""
    assert body["id"] != ts["id"] and body["name"] == "HR set" and body["botType"] == "rag"
    assert client.post(f"/api/v1/test-sets/{ts['id']}/versions").status_code == 409  # a draft already exists
    assert add_case(client, body["id"], question="New?")["question"] == "New?"  # the draft is editable
    # the published original is untouched
    assert client.get(f"/api/v1/test-sets/{ts['id']}").json()["caseCount"] == 1


def test_only_published_sets_can_be_versioned(client):
    ts = make_set(client)
    assert client.post(f"/api/v1/test-sets/{ts['id']}/versions").status_code == 409


def test_list_filters_by_type_and_status(client):
    a = make_set(client, "A")
    make_set(client, "B", "classifier")
    add_case(client, a["id"])
    client.post(f"/api/v1/test-sets/{a['id']}/publish")
    assert [t["name"] for t in client.get("/api/v1/test-sets?botType=rag").json()] == ["A"]
    assert [t["name"] for t in client.get("/api/v1/test-sets?status=draft").json()] == ["B"]
    assert [t["name"] for t in client.get("/api/v1/test-sets?botType=rag&status=published").json()] == ["A"]
    assert client.get("/api/v1/test-sets?status=bogus").status_code == 422


def test_unknown_set_is_404(client):
    assert client.get("/api/v1/test-sets/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/api/v1/test-sets/abc").status_code == 404


@pytest.mark.parametrize("case", [
    {"botType": "conversational", "title": "Leave chat", "turns": [{"user": "hi", "expectedBehaviour": "greet"}], "expectsRefusal": False},
    DATASET_CASE,
])
def test_other_bot_types_are_stored_too(client, case):
    ts = make_set(client, "Other", case["botType"])
    res = client.post(f"/api/v1/test-sets/{ts['id']}/cases", json=case)
    assert res.status_code == 201 and res.json()["botType"] == case["botType"]


def test_a_conversational_case_keeps_its_source_context(client):
    ts = make_set(client, "Chats", "conversational")
    case = {"botType": "conversational", "title": "Compensation", "turns": [{"user": "What if my UPI payment fails?", "expectedBehaviour": "The bot should state T+1."}],
            "expectsRefusal": False, "expectedContext": "UPI reversals are due within T+1 day."}
    res = client.post(f"/api/v1/test-sets/{ts['id']}/cases", json=case)
    assert res.status_code == 201 and res.json()["expectedContext"] == "UPI reversals are due within T+1 day."
    assert client.get(f"/api/v1/test-sets/{ts['id']}").json()["cases"][0]["expectedContext"].startswith("UPI")
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases", json={**case, "expectedContext": "x" * 6001}).status_code == 422
    assert client.post(f"/api/v1/test-sets/{ts['id']}/publish").status_code == 200  # still publishable


# ----------------------------------------------------------------------------- classifier (dataset case)
def test_a_dataset_case_is_stored_and_the_set_publishes_with_a_checksum_that_covers_the_dataset_checksums(client):
    ts = make_set(client, "Adult audit", "classifier")
    res = client.post(f"/api/v1/test-sets/{ts['id']}/cases", json=DATASET_CASE)
    assert res.status_code == 201 and res.json()["sensitiveAttributes"] == ["sex", "race"] and res.json()["scoringChecksum"] == "a" * 64
    published = client.post(f"/api/v1/test-sets/{ts['id']}/publish").json()
    assert published["status"] == "published" and len(published["checksum"]) == 64

    other = make_set(client, "Adult audit 2", "classifier")
    client.post(f"/api/v1/test-sets/{other['id']}/cases", json={**DATASET_CASE, "scoringChecksum": "c" * 64})
    assert client.post(f"/api/v1/test-sets/{other['id']}/publish").json()["checksum"] != published["checksum"]  # a changed dataset changes the set's hash


def test_no_sensitive_attribute_is_allowed(client):
    ts = make_set(client, "No attrs", "classifier")
    res = client.post(f"/api/v1/test-sets/{ts['id']}/cases", json={**DATASET_CASE, "sensitiveAttributes": []})
    assert res.status_code == 201 and res.json()["sensitiveAttributes"] == []
    assert client.post(f"/api/v1/test-sets/{ts['id']}/publish").status_code == 200


def test_the_old_document_classifier_case_is_rejected(client):
    ts = make_set(client, "Old", "classifier")
    old = {"botType": "classifier", "documentText": "Invoice no 1", "fileName": "a.pdf", "expectedLabel": "Invoice"}
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases", json=old).status_code == 422
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases", json={**DATASET_CASE, "expectedLabel": "x"}).status_code == 422


def test_a_classifier_set_holds_exactly_one_case(client):
    ts = make_set(client, "One", "classifier")
    assert client.post(f"/api/v1/test-sets/{ts['id']}/cases", json=DATASET_CASE).status_code == 201
    second = client.post(f"/api/v1/test-sets/{ts['id']}/cases", json=DATASET_CASE)
    assert second.status_code == 409 and "exactly one" in second.json()["detail"]


@pytest.mark.parametrize("missing", ["scoringDataset", "scoringChecksum", "currentDataset", "currentChecksum"])
def test_a_dataset_case_is_incomplete_until_both_datasets_are_chosen(client, missing):
    ts = make_set(client, "Incomplete", "classifier")
    client.post(f"/api/v1/test-sets/{ts['id']}/cases", json={**DATASET_CASE, missing: ""})  # a draft may be incomplete
    res = client.post(f"/api/v1/test-sets/{ts['id']}/publish")
    assert res.status_code == 409 and "incomplete" in res.json()["detail"]


def test_dataset_case_validation_limits(client):
    ts = make_set(client, "Limits", "classifier")
    url = f"/api/v1/test-sets/{ts['id']}/cases"
    assert client.post(url, json={**DATASET_CASE, "scoringDataset": "x" * 101}).status_code == 422
    assert client.post(url, json={**DATASET_CASE, "sensitiveAttributes": [""]}).status_code == 422
    assert client.post(url, json={**DATASET_CASE, "notes": "x" * 2001}).status_code == 422

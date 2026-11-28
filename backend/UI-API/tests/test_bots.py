import re

CAMEL = re.compile(r"^[a-z][a-zA-Z0-9]*$")


def test_bot_response_shape_is_camel_case_with_string_id(client):
    r = client.get("/api/v1/bots/1")
    assert r.status_code == 200
    assert r.json() == {
        "id": "1",
        "name": "HR_Policy_Rag_bot",
        "type": "rag",
        "description": "HR",
        "endpointUrl": "https://placeholder.invalid/rag/hr-policy/ask",
    }
    assert all(CAMEL.match(k) for k in r.json())


def test_endpoint_url_can_be_null(client):
    r = client.get("/api/v1/bots/4")
    assert r.status_code == 200
    assert r.json()["endpointUrl"] is None
    assert r.json()["type"] == "conversational"


def test_list_returns_only_active_bots_of_active_types(client):
    names = [b["name"] for b in client.get("/api/v1/bots").json()]
    assert len(names) == 6
    assert "Inactive_Rag_bot" not in names and "Bot_Of_Inactive_Type" not in names


def test_list_items_are_all_well_formed(client):
    for b in client.get("/api/v1/bots").json():
        assert set(b) == {"id", "name", "type", "description", "endpointUrl"}
        assert isinstance(b["id"], str) and b["id"].isdigit()


def test_type_filter(client):
    for code, count in (("rag", 2), ("conversational", 2), ("classifier", 2)):
        bots = client.get("/api/v1/bots", params={"type": code}).json()
        assert len(bots) == count
        assert {b["type"] for b in bots} == {code}


def test_invalid_type_is_rejected_with_clean_json(client):
    r = client.get("/api/v1/bots", params={"type": "spaceship"})
    assert r.status_code == 422
    assert "type" in r.json()["detail"]


def test_unknown_bot_returns_404(client):
    for bot_id in ("999", "abc", "-1", "7", "8"):  # missing, non-numeric, negative, inactive bot, inactive type
        r = client.get(f"/api/v1/bots/{bot_id}")
        assert r.status_code == 404
        assert r.json() == {"detail": "Bot not found"}


def test_bot_types_only_active_and_shaped(client):
    r = client.get("/api/v1/bot-types")
    assert r.status_code == 200
    assert r.json() == [
        {"id": "1", "code": "rag", "name": "RAG", "description": "RAG bots"},
        {"id": "2", "code": "conversational", "name": "Conversational", "description": None},
        {"id": "3", "code": "classifier", "name": "ML Chatbot", "description": "ML"},
    ]

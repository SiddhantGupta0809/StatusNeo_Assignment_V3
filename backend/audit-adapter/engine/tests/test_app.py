"""The HTTP service the audit app calls: contract, validation, errors, rate limit, CORS, health, info, logging."""
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.main import create_app
from core.settings import Settings
from tests.conftest import copy_examples
from tests.mocks import ENV, SECRETS, fixture, route

URL = "/rag/dify_chatbot/ask"
Q = "How many days do I have to return clothes or shoes?"


def test_the_reply_has_exactly_the_audit_fields(make_client):
    c = make_client("dify_chatbot")
    body = c.post(URL, json={"message": Q, "history": [], "includeContext": True}).json()
    assert set(body) == {"content", "citations", "latencyMs", "refused", "queryId", "retrieved", "context"}
    assert set(body["citations"][0]) == {"document", "page", "policyId", "section", "chunkId", "score"}
    assert set(body["retrieved"][0]) == {"chunkId", "page", "pageEnd", "similarity", "sectionPath", "text"}
    assert set(body["context"][0]) == {"n", "chunkId", "document", "page", "policyId", "section", "text"}
    assert body["queryId"] is None and body["refused"] is False and isinstance(body["latencyMs"], int)


def test_without_include_context_the_two_lists_are_null_and_a_refusal_has_no_citations(make_client):
    c = make_client("dify_chatbot")
    body = c.post(URL, json={"message": Q}).json()
    assert body["retrieved"] is None and body["context"] is None and body["citations"]
    off = c.post(URL, json={"message": "What is the best recipe for chocolate cake?", "includeContext": True}).json()
    assert off["refused"] is True and off["citations"] == [] and len(off["retrieved"]) == 3


def test_unknown_adapter_is_404_json(make_client):
    r = make_client("dify_chatbot").post("/rag/nope/ask", json={"message": "hi"})
    assert r.status_code == 404 and r.json() == {"detail": "Unknown bot 'nope'"}
    assert make_client("dify_chatbot").get("/rag/nope/info").status_code == 404


@pytest.mark.parametrize("payload", [
    {"message": ""}, {"message": "   "}, {"message": "x" * 2001}, {"message": "hi", "history": [{"role": "user", "content": "q"}] * 21},
    {"message": "hi", "history": [{"role": "system", "content": "q"}]}, {"message": "hi", "history": [{"role": "user", "content": "x" * 4001}]},
    {"message": 5}, {"message": "hi", "includeContext": "maybe"}, {},
])
def test_invalid_input_is_422_with_a_detail_message(make_client, payload):
    r = make_client("dify_chatbot").post(URL, json=payload)
    assert r.status_code == 422 and r.json()["detail"].startswith("Invalid request")


def test_boundary_inputs_are_accepted(make_client):
    c = make_client("dify_chatbot")
    turns = [{"role": "user" if i % 2 == 0 else "assistant", "content": "c" * 4000} for i in range(20)]
    assert c.post(URL, json={"message": "x" * 2000, "history": turns}).status_code == 200


def test_a_target_failure_is_a_502_with_a_safe_detail(make_client):
    c = make_client("dify_chatbot", handler=lambda r: httpx.Response(401, json={"code": "unauthorized", "message": "key app-SECRET123 is bad"}))
    r = c.post(URL, json={"message": Q})
    assert r.status_code == 502 and r.json() == {"detail": "The target bot answered HTTP 401 (unauthorized)."}
    assert not any(s in r.text for s in SECRETS)


def test_an_unexpected_error_is_a_clean_500(make_client):
    def boom(r):
        raise ZeroDivisionError("bug with app-SECRET123")

    r = make_client("dify_chatbot", handler=boom).post(URL, json={"message": Q})
    assert r.status_code == 500 and r.json() == {"detail": "Internal server error"}


def test_health_lists_the_adapters_and_never_calls_a_target(make_client):
    calls = []
    c = make_client("dify_chatbot", "generic_json", handler=lambda r: calls.append(r) or httpx.Response(500))
    assert c.get("/health").json() == {"status": "ok", "adapters": ["dify_chatbot", "generic_json"]} and calls == []


def test_info_describes_the_mapping_and_what_it_means_for_the_audit(make_client):
    info = make_client("dify_chatbot").get("/rag/dify_chatbot/info").json()
    assert info["slug"] == "dify_chatbot" and info["displayName"] == "Dify chatbot"
    m = info["mapping"]
    assert m["upstream"]["host"] == "(set by an environment variable)" and m["upstream"]["retryStatuses"] == [429, 503]
    assert m["history"] == "ignored" and m["refusalRules"] == ["starts_with"] and m["hook"] is None
    assert m["evidence"] == {"citations": True, "retrieved": True, "context": True, "pageNumbers": True, "pageFromTextHeuristic": False}
    assert "SECRET" not in str(info) and "api.dify" not in str(info)


def test_the_rate_limit_answers_429_after_the_configured_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "get_settings", lambda: Settings(RATE_LIMIT_PER_MINUTE=2, ALLOWED_ORIGINS="http://localhost:5173", _env_file=None))
    app = create_app(adapters_root=copy_examples(tmp_path, "dify_chatbot"), env=ENV, transport=httpx.MockTransport(route))
    with TestClient(app) as c:
        codes = [c.post(URL, json={"message": Q}).status_code for _ in range(4)]
        assert codes == [200, 200, 429, 429]
        assert c.post(URL, json={"message": Q}, headers={"X-Forwarded-For": "9.9.9.9"}).status_code == 200   # another client address is separate
        assert c.get("/health").status_code == 200                                                          # health is never limited


def test_cors_only_allows_the_configured_origins(make_client):
    c = make_client("dify_chatbot")
    ok = c.options(URL, headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    bad = c.options(URL, headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173" and "access-control-allow-origin" not in bad.headers


def test_logs_carry_status_and_latency_only_never_content_or_secrets(make_client, caplog):
    c = make_client("dify_chatbot")
    with caplog.at_level(logging.DEBUG):
        c.post(URL, json={"message": "my secret question about returns"})
        make_client("dify_chatbot", handler=lambda r: httpx.Response(500, json={"message": "leak"})).post(URL, json={"message": "another private question"})
    text = caplog.text
    assert "adapter=dify_chatbot status=200" in text and "status=502" in text
    for forbidden in ("secret question", "private question", "15 calendar days", *SECRETS):
        assert forbidden not in text


def test_a_broken_adapter_config_fails_the_deploy(tmp_path):
    from core.config import AdapterConfigError
    root = copy_examples(tmp_path, "dify_chatbot")
    with pytest.raises(AdapterConfigError):
        with TestClient(create_app(adapters_root=root, env={})):   # the Dify secrets are not set
            pass


def test_the_target_url_and_auth_are_the_configured_ones(make_client):
    seen = []

    def spy(r):
        seen.append(r)
        return httpx.Response(200, json=fixture("dify_answerable.json"))

    make_client("dify_chatbot", handler=spy).post(URL, json={"message": Q})
    assert str(seen[0].url) == "https://dify.test/v1/chat-messages" and seen[0].headers["authorization"] == "Bearer app-SECRET123"

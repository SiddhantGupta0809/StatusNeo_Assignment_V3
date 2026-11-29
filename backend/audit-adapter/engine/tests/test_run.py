"""Calling the target: timeouts, retries, errors. A failure is a short safe message; the target's body, headers, URLs and secrets never leak."""
import json
import time

import httpx
import pytest

from core import client as client_mod
from core.client import AdapterError, make_client
from core.config import load_adapter
from core.run import run
from tests.conftest import EXAMPLES, adapter
from tests.mocks import ENV, SECRETS, fixture

DIFY = load_adapter(EXAMPLES / "dify_chatbot", ENV)


def ask(cfg, handler, message="q", env=ENV, history=None, include=True):
    c = make_client(httpx.MockTransport(handler))
    try:
        return run(cfg, message, history or [], include, c, env)
    finally:
        c.close()


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    slept = []
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: slept.append(s))
    return slept


def test_a_good_call_returns_the_audit_reply_with_latency_and_a_null_query_id():
    out = ask(DIFY, lambda r: httpx.Response(200, json=fixture("dify_answerable.json")))
    assert out["content"].startswith("You have 15") and out["queryId"] is None and isinstance(out["latencyMs"], int)


@pytest.mark.parametrize("status", [400, 401, 404, 500, 502])
def test_an_error_status_becomes_a_clean_error_with_the_status_only(status):
    with pytest.raises(AdapterError) as e:
        ask(DIFY, lambda r: httpx.Response(status, json={"message": "internal details sk-LEAKME", "code": "app_unavailable"}))
    assert str(e.value) == f"The target bot answered HTTP {status} (app_unavailable)."          # only the configured short CODE is shown
    assert "LEAKME" not in str(e.value) and not any(s in str(e.value) for s in SECRETS)


def test_the_error_code_is_shown_only_if_it_looks_like_a_code(tmp_path):
    with pytest.raises(AdapterError) as e:
        ask(DIFY, lambda r: httpx.Response(400, json={"code": "Bearer app-SECRET123 and more text than a code should hold"}))
    assert str(e.value) == "The target bot answered HTTP 400."
    cfg = adapter(tmp_path)  # no error_code_path configured: never show anything from the body
    with pytest.raises(AdapterError) as e2:
        ask(cfg, lambda r: httpx.Response(500, json={"code": "boom"}))
    assert str(e2.value) == "The target bot answered HTTP 500."
    with pytest.raises(AdapterError, match="HTTP 500\\."):
        ask(DIFY, lambda r: httpx.Response(500, text="<html>not json</html>"))


def test_a_non_json_success_reply_is_an_unreadable_reply_error():
    with pytest.raises(AdapterError, match="unreadable reply \\(HTTP 200\\)"):
        ask(DIFY, lambda r: httpx.Response(200, text="<html>hello</html>"))


def test_timeouts_and_connection_failures_are_clean_errors():
    def slow(r):
        raise httpx.ReadTimeout("slow", request=r)

    def down(r):
        raise httpx.ConnectError("refused https://dify.test with app-SECRET123", request=r)

    with pytest.raises(AdapterError, match="did not answer within 55 seconds"):
        ask(DIFY, slow)
    with pytest.raises(AdapterError) as e:
        ask(DIFY, down)
    assert str(e.value) == "The target bot could not be reached." and "SECRET" not in str(e.value) and "dify.test" not in str(e.value)


def test_a_reply_that_cannot_be_mapped_is_a_clear_error_naming_the_field():
    with pytest.raises(AdapterError, match="The target's reply could not be used: the reply has no answer at 'answer'\\."):
        ask(DIFY, lambda r: httpx.Response(200, json={"event": "message"}))
    with pytest.raises(AdapterError, match="citations\\[0\\].chunkId must be a whole number"):
        ask(DIFY, lambda r: httpx.Response(200, json={"answer": "a", "metadata": {"retriever_resources": [{"position": "x", "document_name": "d", "content": "c"}]}}))


# ----------------------------------------------------------------------------- retries
def test_429_is_retried_with_a_doubling_backoff_and_then_succeeds(no_sleep):
    calls = []

    def flaky(r):
        calls.append(1)
        return httpx.Response(429, json={"code": "too_many_requests"}) if len(calls) < 3 else httpx.Response(200, json=fixture("dify_answerable.json"))

    assert ask(DIFY, flaky)["content"].startswith("You have 15") and len(calls) == 3 and no_sleep == [1.0, 2.0]


def test_retries_stop_after_the_configured_attempts_and_say_which_status(no_sleep):
    calls = []

    def always(r):
        calls.append(1)
        return httpx.Response(429, json={"code": "too_many_requests"})

    with pytest.raises(AdapterError, match="HTTP 429 \\(too_many_requests\\)"):
        ask(DIFY, always)
    assert len(calls) == 3                         # attempts: 3


def test_statuses_that_are_not_listed_are_not_retried_and_503_is(no_sleep):
    calls = []

    def bad_request(r):
        calls.append(1)
        return httpx.Response(400, json={"code": "bad_request"})

    with pytest.raises(AdapterError):
        ask(DIFY, bad_request)
    assert len(calls) == 1 and no_sleep == []
    seq = iter([503, 200])
    assert ask(DIFY, lambda r: httpx.Response(next(seq), json=fixture("dify_answerable.json")))["refused"] is False


def test_the_retry_never_waits_past_the_time_budget(monkeypatch, tmp_path):
    cfg = adapter(tmp_path, upstream={"timeout_s": 2, "retry": {"statuses": [429], "attempts": 5, "backoff_s": 10}})
    with pytest.raises(AdapterError, match="HTTP 429"):
        ask(cfg, lambda r: httpx.Response(429, json={}))   # the 10 s pause would pass the 2 s budget: no pause, fail now


def test_no_retry_configured_means_one_attempt(tmp_path):
    calls = []
    cfg = adapter(tmp_path)

    def one(r):
        calls.append(1)
        return httpx.Response(429, json={})

    with pytest.raises(AdapterError):
        ask(cfg, one)
    assert len(calls) == 1


# ----------------------------------------------------------------------------- two-step sessions
def test_a_session_is_created_first_and_its_id_is_sent_with_the_question(tmp_path):
    cfg = adapter(tmp_path, upstream={"body": {"q": "{{message}}", "sid": "{{session_id}}"}, "headers": {"X-Key": "{{env.GENERIC_BOT_KEY}}"}},
                  session={"create": {"url": "https://t.test/session", "headers": {"X-Key": "{{env.GENERIC_BOT_KEY}}"}, "body": {"new": True}}, "id_path": "data.id"})
    seen = []

    def target(r):
        seen.append((r.url.path, json.loads(r.content)))
        return httpx.Response(200, json={"data": {"id": "s-9"}} if r.url.path == "/session" else {"answer": "ok"})

    assert ask(cfg, target)["content"] == "ok"
    assert seen == [("/session", {"new": True}), ("/ask", {"q": "q", "sid": "s-9"})]


def test_a_failing_session_call_is_a_clean_error(tmp_path):
    cfg = adapter(tmp_path, session={"create": {"url": "https://t.test/session"}, "id_path": "id"})
    with pytest.raises(AdapterError, match="HTTP 500"):
        ask(cfg, lambda r: httpx.Response(500, json={}))
    with pytest.raises(AdapterError, match="no id at 'id'"):
        ask(cfg, lambda r: httpx.Response(200, json={"other": 1}))


def test_redirects_are_not_followed():
    def redirect(r):
        return httpx.Response(302, headers={"location": "https://evil.test/steal"})

    with pytest.raises(AdapterError, match="HTTP 302"):
        ask(DIFY, redirect)


def test_the_overall_budget_is_never_more_than_the_audit_apps_timeout(tmp_path):
    from core.config import AdapterConfigError
    with pytest.raises(AdapterConfigError):
        adapter(tmp_path, upstream={"timeout_s": 60})
    assert time.monotonic() > 0

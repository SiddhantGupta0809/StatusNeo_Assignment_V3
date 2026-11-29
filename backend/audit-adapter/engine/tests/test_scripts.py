"""scripts/try_upstream.py: debug a mapping without the audit app, with every secret masked."""
import json

import httpx
import pytest

from core.client import make_client
from scripts import try_upstream as tu
from tests.conftest import EXAMPLES
from tests.mocks import ENV, SECRETS, route


@pytest.fixture
def env(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)


def run(capsys, *args):
    code = tu.main(["--adapters-dir", str(EXAMPLES), *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_a_dry_run_shows_the_request_that_would_be_sent_and_sends_nothing(capsys, env, monkeypatch):
    monkeypatch.setattr(tu, "make_client", lambda: (_ for _ in ()).throw(AssertionError("a dry run must not send")))
    code, out, _ = run(capsys, "dify_chatbot", "How many days?")
    assert code == 0 and "would be sent" in out and "dry run: nothing was sent" in out
    assert "POST <env DIFY_BASE_URL>/chat-messages" in out and "Authorization: ***" in out
    assert '"query": "How many days?"' in out and '"response_mode": "blocking"' in out
    assert not any(s in out for s in SECRETS) and "dify.test" not in out


def test_fake_env_lets_you_inspect_a_mapping_without_any_secret(capsys, monkeypatch):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    code, out, _ = run(capsys, "with_chunks", "q", "--fake-env")
    assert code == 0 and "Authorization: ***" in out and '"question": "q"' in out
    code, _, err = run(capsys, "with_chunks", "q")                      # without --fake-env the unset variable is a clear error
    assert code == 2 and "CHUNKS_BOT_URL is not set" in err
    code, _, err = run(capsys, "with_chunks", "q", "--fake-env", "--send")
    assert code == 2 and "cannot be combined" in err


def test_send_shows_the_raw_reply_and_the_mapped_audit_reply(capsys, env, monkeypatch):
    monkeypatch.setattr(tu, "make_client", lambda: make_client(httpx.MockTransport(route)))
    code, out, _ = run(capsys, "dify_chatbot", "How many days?", "--send")
    assert code == 0 and "RAW REPLY from the target" in out and "MAPPED AUDIT REPLY" in out
    assert '"answer": "You have 15 calendar days to return clothes or shoes."' in out and '"refused": false' in out
    assert not any(s in out for s in SECRETS)


def test_send_calls_the_target_exactly_once_and_maps_the_reply_it_shows(capsys, env, monkeypatch):
    """A model can answer differently every time: the raw reply and the mapped reply must come from ONE call (a bug found with the real Dify app)."""
    answers = iter(["I'm sorry, but I don't have information on this.", "I'm sorry, but I can't provide that."])
    calls = []

    def target(request):
        calls.append(1)
        body = json.loads(__import__("pathlib").Path(__file__).parent.joinpath("fixtures", "dify_off_topic_variant.json").read_text())
        body["answer"] = next(answers)
        return httpx.Response(200, json=body)

    monkeypatch.setattr(tu, "make_client", lambda: make_client(httpx.MockTransport(target)))
    code, out, _ = run(capsys, "dify_chatbot", "What is the best recipe for chocolate cake?", "--send")
    assert code == 0 and len(calls) == 1
    assert out.count("I'm sorry, but I don't have information on this.") == 2 and "can't provide" not in out      # raw and mapped show the same answer
    assert '"refused": true' in out


def test_send_reports_a_reply_that_cannot_be_mapped(capsys, env, monkeypatch):
    monkeypatch.setattr(tu, "make_client", lambda: make_client(httpx.MockTransport(lambda r: httpx.Response(200, json={"event": "message"}))))
    code, _, err = run(capsys, "dify_chatbot", "q", "--send")
    assert code == 1 and "could not be used: the reply has no answer at 'answer'" in err and "Traceback" not in err


def test_send_reports_a_target_failure_without_a_stack_trace(capsys, env, monkeypatch):
    monkeypatch.setattr(tu, "make_client", lambda: make_client(httpx.MockTransport(lambda r: httpx.Response(401, json={"code": "unauthorized"}))))
    code, _, err = run(capsys, "dify_chatbot", "q", "--send")
    assert code == 1 and "FAILED: The target bot answered HTTP 401 (unauthorized)." in err and "Traceback" not in err


def test_history_file_and_hook_request_are_used(capsys, env, tmp_path):
    h = tmp_path / "h.json"
    h.write_text(json.dumps([{"role": "user", "content": "earlier"}, {"role": "assistant", "content": "reply"}]))
    code, out, _ = run(capsys, "chat_completions_style", "now", "--history", str(h))
    assert code == 0 and '"content": "earlier"' in out and '"content": "now"' in out
    code, out, _ = run(capsys, "hook_example", "q")
    assert code == 0 and "X-Signature: ***" in out and "POST https" in out.replace("<env HOOK_BOT_URL>", "https")


def test_unknown_adapter_is_a_clear_config_error(capsys, env):
    code, _, err = run(capsys, "nope", "q")
    assert code == 2 and "config.yaml not found" in err

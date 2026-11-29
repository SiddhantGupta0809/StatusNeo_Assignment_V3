"""Hooks: an escape hatch loaded only from the adapter's own folder; what they return is validated like the declarative mapping."""
import json

import httpx
import pytest

from core import hooks
from core.client import AdapterError, make_client as core_client
from core.config import AdapterConfigError, load_adapter
from core.run import run
from tests.conftest import adapter, write_adapter, BASE
from tests.mocks import ENV, route

URL = "/rag/hook_example/ask"


def test_the_hook_example_signs_the_request_and_parses_its_odd_reply(make_client):
    body = make_client("hook_example").post(URL, json={"message": "How long do returns take?", "includeContext": True}).json()
    assert body["content"] == "Returns take 15 days" and body["refused"] is False
    assert [(c["document"], c["page"], c["chunkId"]) for c in body["citations"]] == [("handbook.pdf", 7, 1), ("handbook.pdf", 8, 2)]
    assert body["retrieved"] is None and body["context"] is None        # the hook gave none: nothing is invented
    off = make_client("hook_example").post(URL, json={"message": "recipe for chocolate cake"}).json()
    assert off["refused"] is True and off["citations"] == []


def write_hook(tmp_path, code, slug="t"):
    folder = write_adapter(tmp_path, BASE, slug)
    (folder / "hook.py").write_text(code)
    return folder


def call(cfg, reply_body=None, message="q"):
    c = core_client(httpx.MockTransport(lambda r: httpx.Response(200, json=reply_body or {"answer": "plain"})))
    try:
        return run(cfg, message, [], True, c, ENV)
    finally:
        c.close()


def test_a_hook_that_returns_none_falls_back_to_the_declarative_mapping(tmp_path):
    folder = write_hook(tmp_path, "def build_request(m, h, ctx):\n    return None\ndef parse_response(b, ctx):\n    return None\n")
    assert call(load_adapter(folder, ENV))["content"] == "plain"


def test_build_request_can_replace_the_whole_request(tmp_path):
    folder = write_hook(tmp_path, "def build_request(m, h, ctx):\n    return {'method': 'get', 'url': 'https://other.test/x', 'params': {'q': m}, 'headers': {'X-A': ctx.env['GENERIC_BOT_KEY']}}\n")
    seen = []

    def target(r):
        seen.append(r)
        return httpx.Response(200, json={"answer": "ok"})

    c = core_client(httpx.MockTransport(target))
    run(load_adapter(folder, ENV), "hello", [], False, c, ENV)
    assert seen[0].method == "GET" and str(seen[0].url) == "https://other.test/x?q=hello" and seen[0].headers["x-a"] == "gk-SECRET456"


def test_hook_replies_are_validated_like_the_declarative_mapping(tmp_path):
    folder = write_hook(tmp_path, "def parse_response(b, ctx):\n    return {'content': 'a', 'citations': [{'document': 'd', 'page': '7'}, {'document': 'e'}], 'retrieved': [{'text': 't', 'similarity': '0.5'}]}\n")
    out = call(load_adapter(folder, ENV))
    assert [c["page"] for c in out["citations"]] == [7, None] and [c["chunkId"] for c in out["citations"]] == [1, 2]
    assert out["retrieved"][0]["similarity"] == 0.5 and out["context"] is None


@pytest.mark.parametrize("returned, text", [
    ("'text only'", "must return an object"), ("{'content': ''}", "non-empty 'content'"), ("{'content': 5}", "non-empty 'content'"),
    ("{'content': 'a', 'citations': 'x'}", "list of objects"), ("{'content': 'a', 'citations': [{'page': 1}]}", "document is missing"),
    ("{'content': 'a', 'citations': [{'document': 'd', 'page': 'p4'}]}", "page must be a whole number"),
    ("{'content': 'a', 'retrieved': [{'similarity': 1}]}", "text is missing"),
])
def test_a_hook_that_returns_the_wrong_shape_is_a_clean_502(tmp_path, returned, text):
    folder = write_hook(tmp_path, f"def parse_response(b, ctx):\n    return {returned}\n")
    with pytest.raises(AdapterError, match=text):
        call(load_adapter(folder, ENV))


def test_a_hook_that_raises_names_only_the_exception_type(tmp_path):
    folder = write_hook(tmp_path, "def parse_response(b, ctx):\n    raise ValueError('contains app-SECRET123')\ndef build_request(m, h, ctx):\n    raise KeyError('secret')\n")
    cfg = load_adapter(folder, ENV)
    with pytest.raises(AdapterError) as e:
        call(cfg)
    assert str(e.value) == "The adapter hook build_request failed (KeyError)." and "SECRET" not in str(e.value)
    folder2 = write_hook(tmp_path, "def parse_response(b, ctx):\n    raise ValueError('contains app-SECRET123')\n", "t2")
    with pytest.raises(AdapterError) as e2:
        call(load_adapter(folder2, ENV))
    assert str(e2.value) == "The adapter hook parse_response failed (ValueError)." and "SECRET" not in str(e2.value)


def test_a_bad_build_request_result_is_rejected(tmp_path):
    cfg = load_adapter(write_hook(tmp_path, "def build_request(m, h, ctx):\n    return {'method': 'POST'}\n"), ENV)
    with pytest.raises(AdapterError, match="must return an object with a 'url'"):
        call(cfg)


def test_the_hook_context_is_read_only_and_has_no_config_object(tmp_path):
    seen = {}
    folder = write_hook(tmp_path, "def parse_response(b, ctx):\n    ctx.env['NEW'] = 1\n")
    with pytest.raises(AdapterError, match="TypeError"):
        call(load_adapter(folder, ENV))
    assert hooks.HookContext.__dataclass_params__.frozen and seen == {}


def test_a_hook_file_must_define_a_function_and_must_load(tmp_path):
    with pytest.raises(AdapterConfigError, match="define build_request"):
        load_adapter(write_hook(tmp_path, "x = 1\n"), ENV)
    with pytest.raises(AdapterConfigError, match="could not be loaded"):
        load_adapter(write_hook(tmp_path, "import not_a_real_module_xyz\n", "t3"), ENV)
    with pytest.raises(AdapterConfigError, match="could not be loaded"):
        load_adapter(write_hook(tmp_path, "def (:\n", "t4"), ENV)


def test_a_hook_symlinked_from_outside_the_adapter_folder_is_refused(tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text("def parse_response(b, ctx):\n    return None\n")
    folder = write_adapter(tmp_path, BASE, "t5")
    (folder / "hook.py").symlink_to(outside)
    with pytest.raises(AdapterConfigError, match="must live directly inside the adapter folder"):
        load_adapter(folder, ENV)


def test_an_adapter_without_a_hook_has_none(tmp_path):
    cfg = adapter(tmp_path)
    assert cfg.hook is None and hooks.hook_request(cfg, "q", [], ENV) is None and hooks.hook_response(cfg, {}, ENV) is None

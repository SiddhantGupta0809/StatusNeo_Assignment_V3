"""Config validation: a typo, a bad path or an unset secret fails the deploy with a clear message (and never prints a secret)."""
import pytest
import yaml

from core.config import AdapterConfigError, discover_adapters, load_adapter
from tests.conftest import BASE, EXAMPLES, adapter, copy_examples, write_adapter
from tests.mocks import ENV, SECRETS


@pytest.mark.parametrize("name", ["dify_chatbot", "generic_json", "with_chunks", "chat_completions_style", "hook_example"])
def test_every_example_loads_with_its_environment(name):
    assert load_adapter(EXAMPLES / name, ENV).slug == name


def test_the_examples_are_not_discovered_as_live_adapters():
    from app.main import ADAPTERS_ROOT
    live = discover_adapters(ADAPTERS_ROOT, ENV)  # whatever real adapters have been added under adapters/<slug>/
    assert not set(live) & {"dify_chatbot", "generic_json", "with_chunks", "chat_completions_style", "hook_example"}  # _examples/ is not scanned


def test_discovery_loads_every_adapter_folder(tmp_path):
    root = copy_examples(tmp_path, "dify_chatbot", "generic_json")
    assert sorted(discover_adapters(root, ENV)) == ["dify_chatbot", "generic_json"]


def test_a_missing_environment_variable_is_named_but_no_value_is_shown(tmp_path):
    env = {k: v for k, v in ENV.items() if k != "DIFY_API_KEY"}
    with pytest.raises(AdapterConfigError, match="environment variable DIFY_API_KEY is not set") as e:
        load_adapter(EXAMPLES / "dify_chatbot", env)
    assert not any(s in str(e.value) for s in SECRETS)


def test_a_typo_in_a_key_fails_loudly(tmp_path):
    with pytest.raises(AdapterConfigError, match="invalid config"):
        load_adapter(write_adapter(tmp_path, {**BASE, "respons": {}}), ENV)
    with pytest.raises(AdapterConfigError, match="invalid config"):
        load_adapter(write_adapter(tmp_path, {**BASE, "upstream": {**BASE["upstream"], "timout_s": 5}}, "t2"), ENV)


def test_the_slug_must_match_the_folder_and_be_a_valid_name(tmp_path):
    folder = write_adapter(tmp_path, BASE, "folder_a")
    raw = yaml.safe_load((folder / "config.yaml").read_text())
    raw["slug"] = "other"
    (folder / "config.yaml").write_text(yaml.safe_dump(raw))
    with pytest.raises(AdapterConfigError, match="must match the folder name"):
        load_adapter(folder, ENV)
    raw["slug"] = "Bad-Slug"
    (folder / "config.yaml").write_text(yaml.safe_dump(raw))
    with pytest.raises(AdapterConfigError, match="invalid config"):
        load_adapter(folder, ENV)


@pytest.mark.parametrize("response, text", [
    ({"content": "a..b"}, "response.content"),
    ({"evidence_list": "x["}, "response.evidence_list"),
    ({"citations": {"fields": {"document": "a"}}}, "has no list"),
    ({"evidence_list": "r", "retrieved": {"fields": {"similarity": "s"}}}, "must map 'text'"),
    ({"evidence_list": "r", "citations": {"fields": {"page": "p"}}}, "must map 'document'"),
    ({"evidence_list": "r", "context": {"fields": {"text": "t"}}}, "must map 'document'"),
    ({"evidence_list": "r", "citations": {"fields": {"document": "d", "bogus": "x"}}}, "unknown field"),
    ({"evidence_list": "r", "citations": {"fields": {"document": "d[x]"}}}, "response.citations.fields.document"),
    ({"refusal": [{"matches": "("}]}, "regular expression"),
    ({"refusal": [{"min_best_score": 0.3}]}, "min_best_score"),
    ({"refusal": [{"path": "x"}]}, "exactly one of: equals, truthy"),
    ({"refusal": [{"path": "x", "equals": 1, "truthy": True}]}, "exactly one of: equals, truthy"),
    ({"refusal": [{"starts_with": ["a"], "matches": "b"}]}, "exactly one of"),
    ({"refusal": [{}]}, "exactly one of"),
    ({"page_from_text": {"regex": "("}}, "regular expression"),
])
def test_invalid_response_mappings_are_rejected_with_a_message(tmp_path, response, text):
    with pytest.raises(AdapterConfigError, match=text):
        adapter(tmp_path, response=response)


@pytest.mark.parametrize("upstream, text", [
    ({"body": {"q": "{{nope}}"}}, "unknown variable"),
    ({"body": {"q": "{{session_id}}"}}, "no session is configured"),
    ({"url": "https://x.test/{{env.NOT_SET}}"}, "NOT_SET is not set"),
    ({"method": "GET", "body": {"q": "x"}}, "not allowed with method GET"),
    ({"timeout_s": 120}, "invalid config"),
    ({"retry": {"attempts": 9}}, "invalid config"),
])
def test_invalid_upstreams_are_rejected(tmp_path, upstream, text):
    with pytest.raises(AdapterConfigError, match=text):
        adapter(tmp_path, upstream=upstream)


def test_a_session_block_allows_the_session_variable_and_checks_its_id_path(tmp_path):
    ok = {"session": {"create": {"url": "https://t.test/s", "body": {}}, "id_path": "id"}}
    cfg = adapter(tmp_path, upstream={"body": {"q": "{{message}}", "sid": "{{session_id}}"}}, **ok)
    assert cfg.session is not None
    with pytest.raises(AdapterConfigError, match="session.id_path"):
        adapter(tmp_path / "b", **{"session": {"create": {"url": "https://t.test/s"}, "id_path": "a["}})


def test_yaml_cannot_set_the_runtime_fields(tmp_path):
    folder = write_adapter(tmp_path, {**BASE, "hook": "x", "adapter_dir": "/etc"})
    with pytest.raises(AdapterConfigError, match="invalid config"):
        load_adapter(folder, ENV)


def test_invalid_yaml_and_a_missing_file_are_clear_errors(tmp_path):
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "config.yaml").write_text("slug: [unclosed")
    with pytest.raises(AdapterConfigError, match="not valid YAML"):
        load_adapter(tmp_path / "bad", ENV)
    with pytest.raises(AdapterConfigError, match="config.yaml not found"):
        load_adapter(tmp_path / "nothing", ENV)
    (tmp_path / "list").mkdir()
    (tmp_path / "list" / "config.yaml").write_text("- a\n- b\n")
    with pytest.raises(AdapterConfigError, match="top level must be a mapping"):
        load_adapter(tmp_path / "list", ENV)


def test_auth_header_is_merged_and_secrets_live_only_in_environment_references():
    for name in ("dify_chatbot", "generic_json", "with_chunks", "chat_completions_style"):
        text = (EXAMPLES / name / "config.yaml").read_text()
        assert "{{env." in text and not any(s in text for s in SECRETS)


def test_the_blank_template_is_a_valid_adapter_once_copied(tmp_path):
    import shutil
    from tests.conftest import EXAMPLES
    folder = tmp_path / "my_bot"
    shutil.copytree(EXAMPLES.parent.parent / "templates" / "adapter", folder)
    (folder / "hook.py").unlink()                       # the hook is optional; the template ships a skeleton
    cfg = load_adapter(folder, {"TARGET_URL": "https://x.test", "TARGET_API_KEY": "k"})
    assert cfg.slug == "my_bot" and cfg.response.refusal[0].starts_with == ["I don't know"]
    assert cfg.has_evidence("citations") and not cfg.has_evidence("retrieved")


def test_the_template_hook_skeleton_loads_and_changes_nothing(tmp_path):
    import shutil
    from tests.conftest import EXAMPLES
    folder = tmp_path / "my_bot"
    shutil.copytree(EXAMPLES.parent.parent / "templates" / "adapter", folder)
    cfg = load_adapter(folder, {"TARGET_URL": "https://x.test", "TARGET_API_KEY": "k"})
    assert cfg.hook is not None and cfg.hook.parse_response({}, None) is None

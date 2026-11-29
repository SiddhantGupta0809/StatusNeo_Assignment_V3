import pytest

from core import paths, templating
from core.paths import MISSING

DOC = {"a": {"b": [{"c": 1}, {"c": 2}, {"x": 3}]}, "n": None, "odd.key": 5, "l": [1, 2, 3], "s": "text", "empty": []}


@pytest.mark.parametrize("path, expected", [
    ("s", "text"), ("a.b[1].c", 2), ("a.b[0]", {"c": 1}), ("l[-1]", 3), ("l[0]", 1), ('["odd.key"]', 5), ("['odd.key']", 5),
    ("a.b[*].c", [1, 2]),            # a wildcard keeps only the elements where the rest of the path exists
    ("l[*]", [1, 2, 3]), ("empty[*]", []), ("n", None),
])
def test_paths_read_values(path, expected):
    assert paths.get(DOC, path) == expected


@pytest.mark.parametrize("path", ["zz", "a.zz", "l[9]", "l[-9]", "s.x", "s[0]", "a[*]", "n.x"])
def test_a_missing_path_is_MISSING_not_an_error(path):
    assert paths.get(DOC, path) is MISSING


def test_null_is_present_and_missing_is_not():
    assert paths.get(DOC, "n") is None and paths.get(DOC, "zz") is MISSING and not MISSING


def test_first_of_returns_the_first_path_that_exists():
    assert paths.first_of(DOC, ["zz", "l[0]", "s"]) == 1
    assert paths.first_of(DOC, "s") == "text" and paths.first_of(DOC, ["zz", "yy"]) is MISSING
    assert paths.first_of(DOC, ["n", "s"]) is None  # a null counts as present


@pytest.mark.parametrize("bad", ["", "   ", ".a", "a.", "a..b", "a[", "a[x]", "a[0]b", "a b", "a[1.5]", "a[]", "*", 5, None])
def test_invalid_paths_are_rejected_when_parsed(bad):
    with pytest.raises(paths.PathError):
        paths.parse(bad)


def test_the_error_names_the_path():
    with pytest.raises(paths.PathError, match="a\\[x\\]"):
        paths.parse("a[x]")


# ---------------------------------------------------------------------------- templating
ENV = {"TOKEN": "secret-token", "HOST": "https://x.test"}
VALUES = {"message": "hi", "history": [{"role": "user", "content": "q"}], "history_text": "User: q", "messages": [{"role": "user", "content": "hi"}]}


def test_a_variable_alone_keeps_its_native_type():
    out = templating.render({"query": "{{message}}", "chat_history": "{{history}}", "n": 3, "flag": True}, VALUES, ENV)
    assert out == {"query": "hi", "chat_history": [{"role": "user", "content": "q"}], "n": 3, "flag": True}


def test_a_variable_inside_text_is_inserted_as_text_and_lists_as_json():
    assert templating.render("Say: {{message}}!", VALUES, ENV) == "Say: hi!"
    assert templating.render("h={{history}}", VALUES, ENV) == 'h=[{"role": "user", "content": "q"}]'
    assert templating.render("{{ message }}", VALUES, ENV) == "hi"  # spaces inside the braces are fine


def test_env_variables_are_filled_and_recorded_for_masking():
    used: set[str] = set()
    assert templating.render({"h": "Bearer {{env.TOKEN}}", "u": "{{env.HOST}}/x"}, VALUES, ENV, used) == {"h": "Bearer secret-token", "u": "https://x.test/x"}
    assert used == {"TOKEN", "HOST"}


def test_nested_structures_and_keys_are_rendered():
    assert templating.render({"a": [{"{{message}}": "{{message}}"}]}, VALUES, ENV) == {"a": [{"hi": "hi"}]}


def test_problems_name_unknown_variables_and_unset_env_without_values():
    p = templating.problems({"a": "{{nope}}", "b": "{{env.MISSING}}", "c": "{{message}}", "d": "{{session_id}}"}, env=ENV)
    assert any("unknown variable {{nope}}" in x for x in p) and any("environment variable MISSING is not set" in x for x in p)
    assert any("session_id" in x and "no session" in x for x in p) and not any("message" in x for x in p)
    assert templating.problems("{{session_id}}", env=ENV, allow_session=True) == []
    assert templating.problems("{{env.TOKEN}}", env=ENV) == []
    assert all("secret-token" not in x for x in p)


def test_an_empty_env_value_counts_as_unset():
    assert templating.problems("{{env.X}}", env={"X": ""}) == ["environment variable X is not set"]


def test_non_templates_pass_through():
    assert templating.render({"x": 1, "y": None, "z": ["a", 2]}, VALUES, ENV) == {"x": 1, "y": None, "z": ["a", 2]}

"""Request templates: {{message}}, {{history}}, {{history_text}}, {{messages}}, {{session_id}} and {{env.NAME}}.

JSON-aware: a string that is exactly one variable is replaced by the variable's own value (so {{history}} inside a JSON body inserts a LIST, not
text); a variable inside a longer string is inserted as text (lists and objects as JSON). A variable that does not exist is a config error found
when the config loads, never an empty string at run time.
"""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

VAR = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}\}")
REQUEST_VARS = {"message", "history", "history_text", "messages"}
SESSION_VAR = "session_id"


class TemplateError(ValueError):
    """A template names a variable that does not exist, or an environment variable that is not set."""


def _strings(node: Any):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def variables(template: Any) -> set[str]:
    return {m.group(1) for s in _strings(template) for m in VAR.finditer(s)}


def problems(template: Any, *, env: Mapping[str, str], allow_session: bool = False, allow_request: bool = True) -> list[str]:
    """Human-readable problems with a template (unknown variables, unset environment variables). Never includes a value."""
    allowed = (REQUEST_VARS if allow_request else set()) | ({SESSION_VAR} if allow_session else set())
    out = []
    for name in sorted(variables(template)):
        if name.startswith("env."):
            if not env.get(name[4:]):
                out.append(f"environment variable {name[4:]} is not set")
        elif name not in allowed:
            out.append(f"unknown variable {{{{{name}}}}}" + (" (no session is configured)" if name == SESSION_VAR else ""))
    return out


def render(template: Any, values: Mapping[str, Any], env: Mapping[str, str], used_env: set[str] | None = None) -> Any:
    """Fill a template. `used_env` collects the environment variables used, so their values can be masked in debug output."""
    if isinstance(template, dict):
        return {render(k, values, env, used_env): render(v, values, env, used_env) for k, v in template.items()}
    if isinstance(template, list):
        return [render(v, values, env, used_env) for v in template]
    if not isinstance(template, str):
        return template

    def lookup(name: str) -> Any:
        if name.startswith("env."):
            if used_env is not None:
                used_env.add(name[4:])
            return env[name[4:]]
        return values[name]

    whole = VAR.fullmatch(template.strip())
    if whole and not whole.group(1).startswith("env."):
        return lookup(whole.group(1))  # native value: a list stays a list

    def text(m: re.Match[str]) -> str:
        v = lookup(m.group(1))
        return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)

    return VAR.sub(text, template)

"""A tiny, safe path language for reading values out of a JSON reply. No eval, no dependency.

  answer                          a key
  data.text                       nested keys
  choices[0].message.content      an array index (negative counts from the end)
  sources[*].title                every element of an array (a list of the values that exist)
  ["odd.key"]                     a key that contains a dot or other special characters

A path that does not exist gives MISSING (a value of null is present and is returned as None).
`first_of` takes a path or a list of paths and returns the first that exists.
"""
from __future__ import annotations

import re
from typing import Any


class PathError(ValueError):
    """A path is not valid syntax (reported when the config loads, naming the path)."""


class _Missing:
    def __repr__(self) -> str:
        return "MISSING"

    def __bool__(self) -> bool:
        return False


MISSING = _Missing()
_ALL = "*"


_TOKEN = re.compile(r"""(?:^|\.)([A-Za-z0-9_-]+)|\[(\*|-?\d+|"[^"]*"|'[^']*')\]""")


def parse(path: str) -> list[Any]:
    """Tokens: a str is a key, an int an index, the tuple ("*",) a wildcard."""
    if not isinstance(path, str) or not path.strip():
        raise PathError("a path must be a non-empty string")
    text, pos, tokens = path.strip(), 0, []
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise PathError(f"{path!r}: unexpected {text[pos:pos + 12]!r} at position {pos} (use a.b, a[0], a[*] or [\"odd.key\"])")
        if m.group(1) is not None:
            if pos == 0 and text[0] == ".":
                raise PathError(f"{path!r}: a path cannot start with '.'")
            tokens.append(m.group(1))
        else:
            inner = m.group(2)
            tokens.append((_ALL,) if inner == "*" else int(inner) if inner.lstrip("-").isdigit() else inner[1:-1])
        pos = m.end()
    return tokens


def _walk(obj: Any, tokens: list[Any]) -> Any:
    for pos, tok in enumerate(tokens):
        if isinstance(tok, tuple):  # wildcard
            if not isinstance(obj, list):
                return MISSING
            rest = tokens[pos + 1:]
            out = []
            for el in obj:
                v = _walk(el, rest) if rest else el
                if v is not MISSING:
                    out.append(v)
            return out
        if isinstance(tok, int):
            if not isinstance(obj, list) or not -len(obj) <= tok < len(obj):
                return MISSING
            obj = obj[tok]
        else:
            if not isinstance(obj, dict) or tok not in obj:
                return MISSING
            obj = obj[tok]
    return obj


def get(obj: Any, path: str | list[Any]) -> Any:
    """The value at `path` (a string or already parsed tokens), or MISSING."""
    return _walk(obj, parse(path) if isinstance(path, str) else path)


def first_of(obj: Any, paths: str | list[str]) -> Any:
    for path in [paths] if isinstance(paths, str) else paths:
        value = get(obj, path)
        if value is not MISSING:
            return value
    return MISSING

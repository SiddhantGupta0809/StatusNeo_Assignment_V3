"""Hooks: optional engine/adapters/<slug>/hook.py for a target the declarative mapping cannot express. Loaded only from the adapter's own
folder (core/config.py). Two optional functions:

  build_request(message, history, ctx) -> dict | None     {"method", "url", "headers", "params", "json"}; None = use the declarative request
  parse_response(body, ctx) -> dict | None                {"content", "refused", "citations", "retrieved", "context"}; None = use the declarative mapping

`ctx` has .env (a read-only mapping of environment variables) and .slug. Whatever a hook returns goes through the SAME validation as the
declarative mapping. A hook that raises becomes a 502 naming only the exception type.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

from core.client import AdapterError
from core.config import AdapterConfig
from core.mapper import UpstreamRequest


@dataclass(frozen=True)
class HookContext:
    slug: str
    env: Mapping[str, str]


def _context(cfg: AdapterConfig, env: Mapping[str, str]) -> HookContext:
    return HookContext(cfg.slug, MappingProxyType(dict(env)))


def hook_request(cfg: AdapterConfig, message: str, history: list[dict], env: Mapping[str, str]) -> UpstreamRequest | None:
    fn = getattr(cfg.hook, "build_request", None)
    if not callable(fn):
        return None
    try:
        out: Any = fn(message, history, _context(cfg, env))
    except Exception as exc:  # noqa: BLE001
        raise AdapterError(f"The adapter hook build_request failed ({type(exc).__name__}).") from None
    if out is None:
        return None
    if not isinstance(out, dict) or not isinstance(out.get("url"), str) or not out["url"]:
        raise AdapterError("The adapter hook build_request must return an object with a 'url'.")
    return UpstreamRequest(method=str(out.get("method", "POST")).upper(), url=out["url"], headers={str(k): str(v) for k, v in (out.get("headers") or {}).items()},
                           params=dict(out.get("params") or {}), json=out.get("json"))


def hook_response(cfg: AdapterConfig, body: Any, env: Mapping[str, str]) -> Any:
    """The hook's raw reply (to be validated by the caller), or None to use the declarative mapping."""
    fn = getattr(cfg.hook, "parse_response", None)
    if not callable(fn):
        return None
    try:
        return fn(body, _context(cfg, env))
    except Exception as exc:  # noqa: BLE001
        raise AdapterError(f"The adapter hook parse_response failed ({type(exc).__name__}).") from None

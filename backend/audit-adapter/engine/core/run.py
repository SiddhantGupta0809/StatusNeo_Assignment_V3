"""One audit question: build the target's request, call it, map the reply. Used by the web route and by scripts/try_upstream.py."""
from __future__ import annotations

import os
import time
from typing import Any, Mapping

import httpx

from core import mapper
from core.client import AdapterError, send
from core.config import AdapterConfig
from core.hooks import hook_request, hook_response


def run(cfg: AdapterConfig, message: str, history: list[dict], include_context: bool, client: httpx.Client,
        env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The full audit reply, including latencyMs (the adapter's own end-to-end time, the target call included) and queryId (always null)."""
    env = os.environ if env is None else env
    started = time.perf_counter()
    deadline = time.monotonic() + cfg.upstream.timeout_s
    try:
        session_id = None
        if cfg.session:
            session_id = mapper.session_id_from(cfg, send(client, mapper.build_session_request(cfg, env), cfg.session.create, deadline))
        req = hook_request(cfg, message, history, env) or mapper.build_request(cfg, message, history, env, session_id)
        body = send(client, req, cfg.upstream, deadline)
        raw = hook_response(cfg, body, env)
        reply = mapper.normalise_hook_reply(cfg, raw, include_context) if raw is not None else mapper.normalise(cfg, body, include_context)
    except mapper.MappingError as exc:
        raise AdapterError(f"The target's reply could not be used: {exc}.") from None
    reply["latencyMs"] = int((time.perf_counter() - started) * 1000)
    reply["queryId"] = None
    return reply

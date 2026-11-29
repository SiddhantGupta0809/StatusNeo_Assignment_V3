"""The HTTP call to the target bot: timeout, retry, and error mapping. A failure is an AdapterError with a short, safe message: it never contains
the target's body, its headers, a URL or any secret (only an optional short error CODE the config names)."""
from __future__ import annotations

import re
import time
from typing import Any

import httpx

from core import paths
from core.config import UpstreamConfig
from core.mapper import UpstreamRequest

_CODE = re.compile(r"^[A-Za-z0-9_.:-]{1,60}$")


class AdapterError(Exception):
    """Something between the audit app and the target failed: the message becomes the 502 detail."""


def make_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(transport=transport, follow_redirects=False, limits=httpx.Limits(max_connections=20))


def _error_code(up: UpstreamConfig, resp: httpx.Response) -> str:
    if not up.error_code_path:
        return ""
    try:
        value = paths.get(resp.json(), up.error_code_path)
    except ValueError:
        return ""
    return f" ({value})" if isinstance(value, str) and _CODE.match(value) else ""


def send(client: httpx.Client, req: UpstreamRequest, up: UpstreamConfig, deadline: float) -> Any:
    """Send `req` (retrying the configured statuses inside the time budget) and return the reply's JSON."""
    attempt = 0
    while True:
        attempt += 1
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AdapterError(f"The target bot did not answer within {up.timeout_s:g} seconds.")
        try:
            resp = client.request(req.method, req.url, headers=req.headers, params=req.params or None, json=req.json, timeout=remaining)
        except httpx.TimeoutException:
            raise AdapterError(f"The target bot did not answer within {up.timeout_s:g} seconds.") from None
        except httpx.HTTPError:
            raise AdapterError("The target bot could not be reached.") from None
        if resp.status_code in up.retry.statuses and attempt < up.retry.attempts:
            pause = up.retry.backoff_s * (2 ** (attempt - 1))
            if time.monotonic() + pause < deadline:
                time.sleep(pause)
                continue
        break
    if resp.status_code >= 400:
        raise AdapterError(f"The target bot answered HTTP {resp.status_code}{_error_code(up, resp)}.")
    try:
        return resp.json()
    except ValueError:
        raise AdapterError(f"The target bot returned an unreadable reply (HTTP {resp.status_code}).") from None

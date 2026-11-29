"""Debug a mapping WITHOUT the audit app.

  python -m scripts.try_upstream <slug> "a question"                 show the request that WOULD be sent (nothing is sent)
  python -m scripts.try_upstream <slug> "a question" --send          send it, then show the target's raw reply and the mapped audit reply
  python -m scripts.try_upstream <slug> "q" --fake-env               fill unset environment variables with <NAME> placeholders (dry run only)

Secrets are masked: every environment variable a config references is shown as <env NAME>, never its value.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from core import mapper, templating
from core.client import AdapterError, make_client, send
from core.config import AdapterConfigError, load_adapter
from core.hooks import hook_request, hook_response

ROOT = Path(__file__).resolve().parent.parent / "adapters"
SENSITIVE_WORDS = ("auth", "key", "token", "secret", "signature", "cookie", "password")  # a header whose NAME contains one is always masked


def _mask(text: str, used: dict[str, str]) -> str:
    for name, value in used.items():
        if value:
            text = text.replace(value, f"<env {name}>")
    return text


def _show(obj: Any, used: dict[str, str], limit: int = 4000) -> str:
    text = json.dumps(obj, indent=2, ensure_ascii=False, default=str)
    return _mask(text if len(text) <= limit else text[:limit] + "\n... (truncated)", used)


def _referenced_env(cfg) -> set[str]:
    names: set[str] = set()
    up = [cfg.upstream, *([cfg.session.create] if cfg.session else [])]
    for u in up:
        for part in (u.url, u.headers, u.query, u.body, [u.auth.header, u.auth.value] if u.auth else None):
            names |= {v[4:] for v in templating.variables(part) if v.startswith("env.")}
    return names


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m scripts.try_upstream", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("slug")
    p.add_argument("question")
    p.add_argument("--adapters-dir", type=Path, default=ROOT, help="folder holding <slug>/config.yaml (default: engine/adapters; use adapters/_examples to try an example)")
    p.add_argument("--history", type=Path, help="a JSON file with [{role, content}, ...]")
    p.add_argument("--no-context", action="store_true", help="ask without includeContext")
    p.add_argument("--send", action="store_true", help="really call the target")
    p.add_argument("--fake-env", action="store_true", help="placeholder values for unset environment variables (cannot be combined with --send)")
    args = p.parse_args(argv)
    if args.send and args.fake_env:
        print("--fake-env cannot be combined with --send", file=sys.stderr)
        return 2

    folder = args.adapters_dir / args.slug
    env = dict(os.environ)
    if args.fake_env:  # a first load only to learn which variables the config names
        try:
            raw = (folder / "config.yaml").read_text(encoding="utf-8")
            for name in re.findall(r"\{\{\s*env\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", raw):
                env.setdefault(name, f"<{name}>")
        except OSError as exc:
            print(f"Config error: {exc}", file=sys.stderr)
            return 2
    try:
        cfg = load_adapter(folder, env)
    except AdapterConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2
    used = {n: env[n] for n in _referenced_env(cfg) if n in env}
    history = json.loads(args.history.read_text(encoding="utf-8")) if args.history else []

    try:
        req = hook_request(cfg, args.question, history, env) or mapper.build_request(cfg, args.question, history, env, "<session id>" if cfg.session else None)
    except AdapterError as exc:
        print(f"Hook error: {exc}", file=sys.stderr)
        return 1
    print(f"\nREQUEST that {'is being' if args.send else 'would be'} sent to the target")
    if cfg.session:
        print("  (a session call is made first; its reply provides {{session_id}})")
    print(f"  {req.method} {_mask(req.url, used)}")
    for k, v in req.headers.items():
        print(f"  {k}: {'***' if any(w in k.lower() for w in SENSITIVE_WORDS) else _mask(v, used)}")
    if req.params:
        print(f"  query: {_show(req.params, used)}")
    if req.json is not None:
        print("  body:", _show(req.json, used).replace("\n", "\n  "))
    if not args.send:
        print("\n(dry run: nothing was sent; add --send to call the target)")
        return 0

    client = make_client()
    try:
        started = time.perf_counter()
        deadline = time.monotonic() + cfg.upstream.timeout_s
        if cfg.session:
            sid = mapper.session_id_from(cfg, send(client, mapper.build_session_request(cfg, env), cfg.session.create, deadline))
            req = hook_request(cfg, args.question, history, env) or mapper.build_request(cfg, args.question, history, env, sid)
        body = send(client, req, cfg.upstream, deadline)
        print("\nRAW REPLY from the target")
        print("  " + _show(body, used).replace("\n", "\n  "))
        # map the SAME reply that was just shown (one call to the target, not two: a model can answer differently each time)
        raw = hook_response(cfg, body, env)
        reply = mapper.normalise_hook_reply(cfg, raw, not args.no_context) if raw is not None else mapper.normalise(cfg, body, not args.no_context)
        reply["latencyMs"], reply["queryId"] = int((time.perf_counter() - started) * 1000), None
    except mapper.MappingError as exc:
        print(f"\nFAILED: The target's reply could not be used: {exc}.", file=sys.stderr)
        return 1
    except AdapterError as exc:
        print(f"\nFAILED: {exc}", file=sys.stderr)
        return 1
    finally:
        client.close()
    print("\nMAPPED AUDIT REPLY (what the audit app would receive)")
    print("  " + _show(reply, used).replace("\n", "\n  "))
    return 0


if __name__ == "__main__":
    sys.exit(main())

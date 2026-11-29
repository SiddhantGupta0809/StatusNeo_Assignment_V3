# CLAUDE.md: Audit Adapter

A config-driven connector between the AI Audit App (`../../`) and ANY RAG chatbot. The audit app calls `POST /rag/<slug>/ask` (its fixed contract); the adapter calls the target's own API and translates. Read `README.md` first.

## Commands
```bash
cd engine && source .venv/bin/activate
python -m pytest -q                                              # 188 tests; no network, no secrets (httpx.MockTransport targets)
python -m scripts.try_upstream <slug> "question" --fake-env      # request that would be sent (add --send to call the target; --adapters-dir adapters/_examples for an example)
python -m scripts.check_contract http://localhost:8003 <slug> --question "..." --origin <audit frontend origin>
uvicorn app.main:app --port 8003
```

## Rules
- **Never fabricate evidence.** What the target does not return is omitted (`null`) or an empty `citations` list; an absent list differs from an empty one (the audit app treats them differently); a refusal carries no citations. Values that do not fit the contract types are a 502, never a guess.
- **The audit contract is fixed** (README). Change nothing about the request/response shape without running `check_contract` on every example and a real audit run.
- **Secrets only via `{{env.NAME}}`**, never in configs, logs, error messages, `/info` or debug output (tests assert this with real-looking secret values). Errors show only the target's HTTP status and an optional short CODE the config names; never its body, headers or URL.
- Declarative first (`config.yaml`), hook (`hook.py`) only when needed; hooks load only from the adapter's own folder and are validated like the mapping. No `eval`, no dynamic imports from request data.
- Pure functions for mapping (`core/paths`, `templating`, `mapper`), thin I/O (`core/client`, `app/`). Strict config models (`extra="forbid"`); a bad adapter fails the deploy with a clear message.
- The endpoint is unauthenticated on purpose (the audit app cannot send a key): keep the rate limit, size limits and log hygiene.
- No code is imported from `../UI-API`, `../engine-bots` or `../../../rag-service`; `scripts/check_contract.py` is a self-contained adapted copy of the rag-service's.

## Gotchas
- Commit `engine/adapters/<slug>/` before deploying: an untracked folder means the service starts with no adapter (`/health` lists none).
- Railway root directory is `backend/audit-adapter/engine`. Variables: `ALLOWED_ORIGINS` (the audit frontend's origin), the secrets your adapters reference.
- Dify: Chatbot app only (Agent apps stream), Citations and Attributions ON, Dify words refusals differently on every call (the config matches the opening "I'm sorry, but I don't / can't / cannot..."): the robust fix is a fixed refusal sentence in the Dify app's instructions; passages are ~100 characters because of the knowledge base's chunk size.
- `TestClient(create_app(...))` loads adapters only inside `with` (lifespan); tests pass `adapters_root`, `env` and a `MockTransport`. Name clash: `core.client.make_client` (httpx client) vs the pytest fixture `make_client` (a TestClient factory).
- No real third-party bot is called by the tests; the first live check against a real target is a human step (their own shell has the key): `try_upstream ... --send`, then `check_contract`.

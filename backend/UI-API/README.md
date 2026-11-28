# UI API (FastAPI)

Read-only backend for the AI Audit App's **Playground bot data** (bot types, bots, endpoint URLs).
Python 3.12, FastAPI, SQLAlchemy 2.0, psycopg 3, Pydantic v2. Database: Supabase Postgres (+ pgvector).

```
UI-API/
├── app/
│   ├── main.py          app factory, CORS, /health, JSON error handlers
│   ├── config.py        settings from environment variables
│   ├── db.py            the ONE engine + pool + session dependency (reuse for all future endpoints)
│   ├── models.py        SQLAlchemy models (bot_types, bots)
│   ├── schemas.py       Pydantic response models (camelCase JSON)
│   ├── health.py        db + pgvector checks
│   └── routers/bots.py  /api/v1/bot-types, /api/v1/bots
├── tests/               pytest (SQLite in memory, no Supabase needed)
├── requirements.txt, .env.example, railway.json, .python-version
└── ../database/         SQL migrations live next to this folder (see ../database/README.md)
```

## Database first

Run the migrations in Supabase **in order** before starting the API (details in `../database/README.md`):

1. `../database/migrations/000_rag_schema.sql` (vector tables and search functions)
2. `../database/migrations/001_bot_registry.sql` (bot_types, bots, seed data)

## Run locally

```bash
cd backend/UI-API
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # set DATABASE_URL (Session pooler URI) and ALLOWED_ORIGINS
uvicorn app.main:app --reload
```

- http://localhost:8000/health
- http://localhost:8000/api/v1/bots?type=rag
- http://localhost:8000/docs (interactive API docs)

## Tests

```bash
pytest -q
```

Tests use an in-memory SQLite database and need no network or Supabase. They cover the response
shape (camelCase, `id` as a string, nullable `endpointUrl`), the type filter, an invalid type, the 404
case, `/health` (ok, no pgvector, DB down, not configured), CORS and clean error JSON.

## Endpoints (read-only, prefix `/api/v1`)

| Method | Path | Returns |
|---|---|---|
| GET | `/health` | `{"status":"ok","db":"ok","pgvector":"0.8.0"}`; HTTP 503 with `"status":"degraded"` and a reason if the DB or pgvector check fails |
| GET | `/api/v1/bot-types` | Active bot types: `[{ "id": "1", "code": "rag", "name": "RAG", "description": "…" }]` |
| GET | `/api/v1/bots?type=rag` | Active bots, optionally filtered by `code` (`rag`, `conversational`, `classifier`); other values return 422 |
| GET | `/api/v1/bots/{botId}` | One bot, or 404 `{"detail":"Bot not found"}` |

Bot shape (matches the frontend `Bot` type): 

```json
{ "id": "1", "name": "HR_Policy_Rag_bot", "type": "rag", "description": "…", "endpointUrl": "https://placeholder.invalid/rag/hr-policy/ask" }
```

`id` is `bot_id` as a string, `type` is the bot type's `code`, `endpointUrl` can be `null`.

## Environment variables

| Variable | Required | Notes |
|---|---|---|
| `DATABASE_URL` | yes | Supabase **Session pooler** URI. Converted to `postgresql+psycopg://` in code; `sslmode=require` is added if missing |
| `ALLOWED_ORIGINS` | yes | Comma-separated exact origins, e.g. `http://localhost:5173,https://<app>.vercel.app` |
| `PORT` | no | Railway sets it. Defaults to 8000 locally. Do not set it on Railway |

If `DATABASE_URL` is missing the app still starts and `/health` reports "not configured", which makes deploy problems easy to diagnose.

## Deploy (Railway)

`railway.json` sets the start command (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`) and the health check (`/health`).
Set the service **Root Directory** to `backend/UI-API`, add `DATABASE_URL` and `ALLOWED_ORIGINS`, and generate a domain.

## Design notes

- One pooled engine (`pool_size=5`, `pool_pre_ping=True`) in `db.py`. Future endpoints (RAG, test sets, runs) must use `get_session`, not create their own engine.
- `pgvector` is in `requirements.txt` so vector columns can be mapped later; no vector models or endpoints exist yet.
- Errors are clean JSON; stack traces and connection strings are logged server-side at most by type and never returned.
- Row Level Security is on with no policies. The API connects through the Postgres connection (table owner), not the public Supabase API.

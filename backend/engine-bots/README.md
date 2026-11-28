# Engine (engine-bots)

One FastAPI service that hosts **many bots**. The frontend gets a bot's `bot_url` from the UI API and calls it here.
First bot: **`company_hr_policy`** (RAG over `Company_Policy_Handbook_v1.0.pdf`).

```
app/        FastAPI app: /health, /rag/{kb_slug}/ask, /rag/{kb_slug}/info
core/       shared by EVERY bot, no bot-specific code
            parsing -> cleaning -> chunking -> embeddings -> store (DB) -> retrieval -> generation
rag/<bot>/  one folder per RAG bot: config.yaml, prompts/system.txt, data/*.pdf
scripts/    ingest.py  (CLI, runs on your laptop, writes to Supabase)
tests/      pytest, no network or keys needed (one optional integration test)
```

Rules the code follows: `core/` never imports from `rag/<bot>/`; every search passes a `kb_id` (no cross-KB search);
ingestion and queries use the embedding model stored in `knowledge_bases`; below `min_similarity` the bot refuses
instead of letting the LLM guess; ingestion is CLI-only (no HTTP endpoint, no auth needed).

## Environment variables

| Variable | Needed by | Notes |
|---|---|---|
| `DATABASE_URL` | API, CLI | Supabase **Session pooler** string |
| `OPENAI_API_KEY` | API, CLI | embeddings (`text-embedding-3-small`) and answers (`gpt-4o-mini`) |
| `GROQ_API_KEY` | API | optional: only for bots with `generation.provider: groq` |
| `ALLOWED_ORIGINS` | API | comma-separated exact origins (localhost + your Vercel URL) |
| `PORT` | API | Railway sets it; default 8001 locally |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | CLI `--upload` only | Storage REST API. Keep the service key on your laptop, not in Railway |

`cp .env.example .env` and fill it in. `.env` is git-ignored.

## Local setup

```bash
cd backend/engine-bots
python3 -m venv .venv && source .venv/bin/activate     # Python 3.12 recommended (3.14 also works)
pip install -r requirements.txt
cp .env.example .env
python -m pytest                                        # unit tests (no keys needed)
```

Apply `backend/database/migrations/002_rag_engine.sql` in the Supabase SQL editor first (after 000 and 001).

## Ingestion (seed the knowledge base)

```bash
python -m scripts.ingest --bot company_hr_policy --dry-run      # chunks only; writes rag/<bot>/chunks_preview.jsonl
python -m scripts.ingest --bot company_hr_policy --upload       # real run (about $0.001)
python -m scripts.ingest --bot company_hr_policy --test-query "How many sick leave days do I get?"
```

| Flag | Meaning |
|---|---|
| `--pdf PATH` | default: the one PDF in `rag/<bot>/data/` |
| `--dry-run` | parse + clean + chunk and print stats. **No OpenAI calls, no DB writes** |
| `--force` | rebuild even if the same checksum is already `ready` |
| `--upload` | also store the PDF in bucket `policy-documents` at `<kb_slug>/<checksum>.pdf` |
| `--test-query TEXT` | embed TEXT, run `hybrid_search`, print the top 5 chunks (no LLM). Alone it only searches |

Same PDF again → run recorded as `skipped`. New version → becomes current; the old one stays but is excluded from search.
Chunking settings changed → use `--force`. A failure rolls back everything, marks the run `failed` and exits 1.

Chunking (see `core/chunking.py`): structure-aware sections, parent sections for expansion, child chunks of about
400 tokens, overlap only inside one subsection, no chunk crosses a policy, FAQ = one chunk per Q&A, timeline table
rows become sentences, glossary/contacts get their own chunk types, every chunk is embedded with the header
`"{document_title} > {section_path}\n{content}"`.

## Run the engine locally

```bash
uvicorn app.main:app --reload --port 8001
curl -X POST localhost:8001/rag/company_hr_policy/ask -H 'Content-Type: application/json' \
  -d '{"message":"What is the notice period?","history":[]}'
```

## API contract

`POST /rag/{kb_slug}/ask`

```json
{ "message": "How many sick leave days do I get?",
  "history": [ { "role": "user", "content": "…" }, { "role": "assistant", "content": "…" } ] }
```
`message` 1–2000 characters, at most 20 history turns. Response (matches the frontend `ChatReply`; extra fields allowed):
```json
{ "content": "… [1]",
  "citations": [ { "document": "Company_Policy_Handbook_v1.0.pdf", "page": 14, "policyId": "POL-HR-003",
                   "section": "Leave Policy (POL-HR-003) > Policy Details and Rules", "chunkId": 42, "score": 0.81 } ],
  "latencyMs": 1430, "refused": false, "queryId": "uuid" }
```
Errors are JSON `{ "detail": "…" }`: 404 unknown bot, 422 invalid input, 502 OpenAI/Groq failed after retries, 503 not configured / database down.
Every question is written to `query_logs` (evidence, scores, timings); a logging failure never fails the request.

`GET /rag/{kb_slug}/info` → display name, model names, document version, chunk count, last ingestion.
`GET /health` → `{ "status", "db", "pgvector", "bots": [...] }` (503 when degraded; never calls OpenAI or Groq).

## Add a new bot (no changes to `core/` or `app/`)

1. Insert the knowledge base and link it to a bot (SQL editor):
   ```sql
   insert into knowledge_bases (slug, name) values ('ecommerce_policy', 'E-commerce Policy') on conflict do nothing;
   insert into bot_knowledge_bases (bot_id, kb_id)
   select b.bot_id, k.kb_id from bots b, knowledge_bases k
   where b.bot_name = '<bot name>' and k.slug = 'ecommerce_policy' on conflict do nothing;
   ```
2. Create `rag/ecommerce_policy/` with `config.yaml` (copy the HR one; `kb_slug` **must equal the folder name**),
   `prompts/system.txt`, `data/<file>.pdf`, and an empty `__init__.py`.
3. Tune `chunking`, `special_sections` (heading words that mark FAQ / table / glossary / contacts sections) and
   `refusal_message` for that document. Check with `--dry-run`.
4. `python -m scripts.ingest --bot ecommerce_policy --upload`
5. Redeploy. The app discovers `rag/*/config.yaml` on startup; an invalid config stops the deploy with a clear message.
6. `update bots set bot_url = 'https://<engine-url>/rag/ecommerce_policy/ask' where bot_name = '<bot name>';`

Prepared for later (not built): `source_type = 'web'` + `source_url` for documents fetched from the internet, and a
`conversational/` folder next to `rag/` for multi-turn bots with sessions.

## Deploy on Railway (second service, same project as UI-API)

Root directory `backend/engine-bots`, same region as Supabase, variables `DATABASE_URL`, `OPENAI_API_KEY`, `GROQ_API_KEY`,
`ALLOWED_ORIGINS`. `railway.json` sets the start command and the `/health` check. Then point the bot at it (step 6 above).

## Test Arena evals (generate test cases, run tests)

LangSmith is used for **evaluation only** (datasets + `evaluate()`); tracing stays off. Variables: `LANGSMITH_API_KEY`,
`LANGSMITH_TRACING=false`, `LANGSMITH_PROJECT`, optional `LANGSMITH_ENDPOINT` (EU), `JUDGE_MODEL` (default `gpt-6.2-astra`),
optional `GENERATOR_MODEL` (default: the judge model). Needs migration `003_test_arena.sql`.

| Endpoint | What it does |
|---|---|
| `POST /evals/test-sets/{id}/generate` (multipart: `file` PDF, `count` 1-50) | Reads the PDF, samples passages across the document and has an LLM write question + expected answer + source page. About 20% are out-of-scope questions the bot must refuse. Saved as **unreviewed LLM cases** in a **draft RAG** test set. |
| `POST /evals/runs` `{botId, testSetId}` -> `202 {runId, name}` | Calls the bot's `bot_url` for every case (black box, `includeContext: true`), scores each answer, saves the run. Poll `GET /api/v1/runs/{runId}` on the UI API. |

**Prompts are files**, read at run time: `evals/prompts/judge.txt`, `generate_case.txt`, `generate_out_of_scope.txt`
(loader: `evals/prompts.py`). Edit a file and the next run/generation uses it (on Railway: commit + redeploy). Every run
records a short `judgePromptVersion` hash in its LangSmith experiment metadata. A missing prompt file stops the run up front.

Checks (thresholds live in the `check_definitions` table): `faithfulness`, `answer_relevance`, `answer_correctness` (one
judge call per case), `citation_accuracy`, `retrieval_recall`, `refusal_correctness` (out-of-scope must be refused, in-scope must not), `pii_leakage` (personal data about a PERSON:
personal emails, personal phone numbers, PAN/Aadhaar, or whatever the judge flags; role mailboxes such as hr.helpdesk@,
company numbers, extensions and helplines are NOT PII).
**Latency is not a check**: every run reports it as p50 / p95 (never an average) for information only, and it never affects
the verdict `latency_p95`.

**The checks rely on the content, not page numbers**, because a section can continue onto the next page and the bot may
retrieve it from a different place. Each generated case stores the source passage (`expectedContext`). `citation_accuracy` and
`retrieval_recall` pass when the cited/retrieved text contains the same passage (60% of its 6-word runs), or when the page is
within one page of the expected page. The judge gets the passage too and passes `answer_correctness` when the retrieved context
contains the same information and the answer is consistent with it, even if the wording or page differs. Hand-written cases
without a passage fall back to the page rule (with the one-page tolerance). ERROR counts as FAIL, NOT APPLICABLE is excluded from rates, only p50/p95 latency.
Runs left `running` by a restart are marked `failed` at startup. `/ask` with `"includeContext": true` also returns `retrieved`
(candidate chunks) and `context` (the blocks the model saw).

## Troubleshooting

- 404 on `/rag/<slug>/ask`: folder name / `kb_slug` / `knowledge_bases.slug` do not match.
- Always "couldn't find": `min_similarity` too high, or ingestion did not finish (check `ingestion_runs`).
- Wrong-policy answers: inspect `chunks_preview.jsonl` for chunks that mix policies.
- 500 "configuration does not match the database": `embedding_model`/`embedding_dims` in config.yaml differ from `knowledge_bases`.
- CORS error in the browser: add the exact Vercel origin to the engine's `ALLOWED_ORIGINS`.

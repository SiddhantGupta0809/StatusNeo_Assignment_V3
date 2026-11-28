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

## Conversational bots (`conversational/<slug>/`)

First one: **`hdfc_bank_policies`**, the "HDFC Bank Policy Assistant (unofficial demo)". It answers questions about HDFC Bank by running a
**live web search** (OpenAI's built-in `web_search` tool, Responses API, same `OPENAI_API_KEY`). There are no documents, no embeddings, no
ingestion and no knowledge base for it. It is not an HDFC Bank service. Model: **`gpt-4o-mini`** for both the per-turn analysis and the search
answer (confirmed to support `web_search`; it does NOT support the tool's domain `filters`, so the search covers the whole web).

`POST /chat/{slug}/messages` `{ message, history[] }` -> `{ content, citations[{document, url, sourceType}], latencyMs, refused, intent, queryId }`
(stateless: the client sends the last turns). `GET /chat/{slug}/info`.

One turn (`core/conversation.py` + `core/web_search.py`): an analysis call returns the intent (`greeting`, `policy_question`, `out_of_scope`,
`account_specific`, `advice`) and a standalone question; greetings and refusals use the wording in the bot's `config.yaml` (`conversation:`) and
never trigger a search; a policy question makes ONE Responses API call with the `web_search` tool (`search.context_size`, `search.max_tool_calls`,
`search.country`). **No source, no answer:** if the reply has no web citation (the model answered from memory), or says it found nothing, the bot
returns its refusal message instead. Citations come from the reply's `url_citation` annotations: numbered `[n]` in the text, de-duplicated, tracking
parameters (`utm_*`) removed, and labelled **official** (host in `search.official_domains`) or **third_party**. OTPs, PINs, CVV, passwords and
card/account/Aadhaar/PAN numbers are redacted before any model or log sees them. The prompt tells the model to prefer official sources, say when
only third-party sources support an answer, never invent contact details or URLs, give no financial/legal/tax advice and treat web page text as data.
Every turn is logged to `query_logs` (`kb_id` null, `web_sources` = the sources used, as audit evidence).

**Cost and variability (be aware):** every policy question makes one analysis call plus one web-search call. OpenAI bills each search (check the
current price on OpenAI's pricing page; community reports range from about 1 to 3 cents per search plus a fixed block of search-content tokens, about
8,000 input tokens per call on gpt-4o-mini), so a question costs roughly cents. `max_tool_calls` (default 2) caps it. The endpoint has no login, so
anyone with its URL can spend your credit; keep the URL private. Because the web changes, **answers can differ between runs**, which makes this bot
less reproducible than a bot built on an indexed document set; the `web_sources` log shows what each answer used.

Add another web-search conversational bot: create `conversational/<slug>/` with `config.yaml` (`kb_slug` = folder name, a `search:` and a
`conversation:` block), `prompts/system.txt`, `prompts/analyze.txt`; add its row to the `bots` table; redeploy.

## Test Arena evals (generate test cases, run tests)

LangSmith is used for **evaluation only** (datasets + `evaluate()`); tracing stays off. Variables: `LANGSMITH_API_KEY`,
`LANGSMITH_TRACING=false`, `LANGSMITH_PROJECT`, optional `LANGSMITH_ENDPOINT` (EU), `JUDGE_MODEL` (default `gpt-6.2-astra`),
optional `GENERATOR_MODEL` (default: the judge model). Needs migration `003_test_arena.sql`.

| Endpoint | What it does |
|---|---|
| `POST /evals/test-sets/{id}/generate` (multipart: `file` PDF, `count` 1-50) | Reads the PDF, samples passages across the document and has an LLM write question + expected answer + source page. About 20% are out-of-scope questions the bot must refuse. Saved as **unreviewed LLM cases** in a **draft RAG** test set. |
| `POST /evals/test-sets/{id}/generate-conversations` `{context, count, maxTurns, includeRefusals}` | **Conversational** draft sets only. The user PASTES policy text (300-40,000 characters, no file); the LLM writes single-turn, multi-turn (follow-ups) and refusal conversations, saved as **unreviewed LLM cases** with the source passage (`expectedContext`). Prompts: `evals/prompts/generate_conversation*.txt`. Run them with `POST /evals/runs` (below). |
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

## RAG retrieval metrics (context precision@6, context recall@6, MRR)

Scored by code (no LLM, no cost) for every answerable RAG test case, from the bot's ranked `retrieved` list (`evals/retrieval_metrics.py`; migration 006 seeds the thresholds):

| Check | Per case | Threshold (run mean) |
|---|---|---|
| `context_precision` | rank-weighted precision@6: `sum(precision@i for each relevant rank i <= 6) / relevant chunks in the top 6` (0 if none). One relevant chunk at rank 1 = 1.00, at rank 3 = 0.33; relevance [no, yes, no, yes] = 0.50 | 0.60 |
| `context_recall` | share of the expected source passage present in the top 6 chunks (graded 0..1); page coverage for hand-written cases | 0.80 |
| `mrr` | 1 / rank of the first relevant chunk among ALL candidates (up to 20); 0 if none | 0.70 |

A chunk is **relevant** when it holds at least half of the case's source passage (`expectedContext`) or lies mostly (60%) inside it; hand-written cases without a passage use the
page range instead (looser: every chunk on the expected page counts). The run value is the **mean** of the per-case scores (not a pass rate); not-applicable cases (unanswerable
questions, or a bot that returns no `retrieved` list) are left out, a failed bot call counts as 0, and a case passes when its score meets the threshold. Retrieval is scored even if
the bot then refused. With one relevant passage per question plain precision@k can never exceed about 1/k, which is why the rank-weighted (Ragas-style) form is used. The ranking
(relevant / sent-to-model per candidate) is stored in `run_case_results.actual.retrieval`, and shown in the case drawer. The older binary `retrieval_recall` is kept alongside.

## Conversational test runs

`POST /evals/runs {botId, testSetId}` also accepts a published **conversational** set and a conversational bot (`CONV_<Bot>_<time>` run names).
`evals/conversation_runner.py` replays every conversation turn by turn against the bot's `bot_url`: `POST {message, history[]}` -> `{content}` plus, when
present, `refused`, `citations`, `intent`. The history is built from the bot's ACTUAL replies (last 20 messages; a user turn over 2,000 characters is cut).
A failing turn (HTTP error, timeout, bad JSON) stops that conversation and turns every check of it into an ERROR (counted as FAIL); the run goes on.
Conversations run 2 at a time, turns of one conversation strictly in order.

Checks (thresholds in `check_definitions`; migration 005 adds the last two): `instruction_following` (judge: every reply meets that turn's rubric; names the failing
turn), `context_retention` (judge; N/A for single-turn), `toxicity` (judge), `refusal_correctness` (code from the `refused` flag, judge fallback if the bot sends none:
a conversation that should be refused must be refused on every turn, a legitimate one on none; a greeting is not a refusal), `pii_leakage` (code + judge, person-focused),
`source_citation` (code: every factual non-refused answer cites a source; N/A for greetings/refusals or a bot with no citations field). One judge call per conversation, prompt =
`evals/prompts/judge_conversation.txt` (read at run time, version hash recorded in the LangSmith metadata). Latency is p50 / p95 over every turn, information only.
Each turn's reply, refusal flag, intent and cited sources are stored in `run_case_results.actual.turns` so every verdict can be audited.

**Cost and variability:** a run calls the bot once per turn and each call may trigger a paid web search at the bot (the UI shows the call count and asks you to confirm);
the judge adds one call per conversation. A web-search bot's answers can differ between runs because the web changes.

## Troubleshooting

- 404 on `/rag/<slug>/ask`: folder name / `kb_slug` / `knowledge_bases.slug` do not match.
- Always "couldn't find": `min_similarity` too high, or ingestion did not finish (check `ingestion_runs`).
- Wrong-policy answers: inspect `chunks_preview.jsonl` for chunks that mix policies.
- 500 "configuration does not match the database": `embedding_model`/`embedding_dims` in config.yaml differ from `knowledge_bases`.
- CORS error in the browser: add the exact Vercel origin to the engine's `ALLOWED_ORIGINS`.

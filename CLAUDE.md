# CLAUDE.md: AI Audit App (StatusNeo V3)

Guidance for Claude Code when working in this repository. Read this first; the READMEs, `AI_LOG.md` and `AI_Audit_App_Technical_Design.pdf` have the detail.

## What this is

The **AI Audit App** tests AI systems against fixed pass/fail thresholds and issues **CERTIFIED / NOT CERTIFIED** with evidence. Three bot types:

| Type | Example | How it is audited |
|---|---|---|
| `rag` | HR policy chatbot (`company_hr_policy`) | Q&A cases; code checks + LLM judge (LangSmith); retrieval metrics |
| `conversational` | HDFC Bank web-search bot (`hdfc_bank_policies`, unofficial demo) | Scripted multi-turn conversations; code checks + LLM judge |
| `classifier` | Two UCI Adult models (`adult_logreg`, `adult_gbm`) | Exact metrics: AUC/F1/accuracy with 95% bootstrap CIs, calibration, fairness, drift (PSI). No LLM, no keys |

## Repository layout

```
frontend/                  React 18 + TypeScript + Vite + Tailwind (Vercel). Explained in frontend/EXPLAIN.txt
backend/UI-API/            FastAPI + SQLAlchemy: registry, test sets, run/report reads (Railway)
backend/engine-bots/       FastAPI: serves bots, runs audits, generates cases (Railway)
  app/ core/ evals/ evals/tabular/ rag/ conversational/ classifiers/ ml_datasets/ scripts/ tests/
backend/audit-adapter/     config-driven connector: any RAG chatbot -> this app's bot contract (own README, CLAUDE.md; deploy root engine/)
backend/database/          migrations 000..007 (run by hand in the Supabase SQL editor) + README
Prompts/                   numbered prompt files (1..10) that specified each piece of work
AI_LOG.md                  change log, deviations, open items (update it after every piece of work)
AI_Audit_App_Technical_Design.pdf   technical design document
```

## Commands

```bash
# Engine (use its own venv: backend/engine-bots/.venv)
cd backend/engine-bots && source .venv/bin/activate
python -m pytest -q                       # 380 passed, 1 skipped; no network, DB or keys needed
python -m uvicorn app.main:create_app --factory --port 8001
python -m scripts.ingest --bot company_hr_policy --dry-run
python -m scripts.train_classifiers       # retrain both models (needs internet once; cached in .cache/)

# UI API
cd backend/UI-API && source .venv/bin/activate && python -m pytest -q     # 52 passed
python -m uvicorn app.main:app --port 8000

# Frontend
cd frontend && npx tsc --noEmit && npx vitest run && npm run build        # 88 tests
npm run dev                                                               # needs VITE_API_BASE_URL and VITE_ENGINE_BASE_URL
```

Run all three test suites and `tsc` before saying anything is done. Report real numbers; if something fails or was skipped, say so.

## Audit rules (fixed, never change)

1. **ERROR counts as FAIL.** A bot, model or judge failure is never a silent pass.
2. **NOT APPLICABLE is excluded** from rates and is never shown as 0.
3. **Latency is information only:** p50 / p95, never an average, never a verdict (`latency_p95` rows are ignored).
4. **`check_definitions` is the single source of thresholds** (UI API serves it, Engine decides verdicts from it, frontend displays it). Units: `ratio` (percent), `ms`, `number` (3 decimals).
5. Published test sets are immutable and carry a SHA-256 checksum; changes go through "new version".
6. Do not tune thresholds or models to make a verdict nicer. Fairness failing on Adult is an expected finding.
7. Classifier verdict rule: higher-is-better passes only if the CI **lower** bound meets the threshold; lower-is-better only if the **upper** bound does. No declared sensitive attribute means fairness is NOT APPLICABLE.

## Architecture rules

- **Bots are black boxes over HTTP** (RAG `/ask`, conversational `/messages`, classifier `/predict-batch`). The audit never reads a bot's internals. (The classifier audit also reads the model's `/schema` and `/reference`.)
- **Bots are discovered from folders** (`rag/<slug>/`, `conversational/<slug>/`, `classifiers/<slug>/`). `core/` never imports from a bot folder; no bot-specific wording in `core/`.
- **Runs dispatch through `_PROFILES` in `evals/runner.py`** (prefix, judge prompt, executor). New bot types add a row and a module, not a rewrite.
- **Pure functions for maths**, thin I/O around them. Minimal-change rule: new behaviour goes in new modules; touch existing files only for a stated reason. Do not refactor RAG/conversational code unless asked.
- State is persisted in Postgres (runs, progress, reports); the frontend only polls. A restart marks running runs failed.
- Components in the frontend import data **only from `@/services`**. UI shows ERROR as "counts as FAIL"; verdicts never rely on colour alone.
- Classifier models load only after the **startup self-check** (library versions + golden rows). Missing values are `NaN` everywhere (a `None` vs `NaN` mismatch once changed predictions).
- Prompts for judges/generators are text files in `evals/prompts/`, read at run time (content hash recorded).
- Never invent facts about the code: read it before describing or changing it.

## How we work together

- Pattern: **write a numbered prompt file in `Prompts/` for the user to review, then build when they say "start building"/"build it".** Ask design questions before writing the prompt when decisions are open; do not ask more once answered.
- Keep summaries honest and short: files created/changed (why), decisions and deviations, manual steps left, real numbers from real runs.
- Update `AI_LOG.md` (and the relevant README / `frontend/EXPLAIN.txt`) after each piece of work.
- Do not commit or push unless asked. Do not leave scratch files in the repo; use the session scratchpad for temp scripts and screenshots.
- Secrets: never put keys or connection strings in code, git or chat. Only `.env.example` files are committed; `.env` is ignored. The user pastes keys into `.env`, Railway or Vercel.

## Environment gotchas (learned the hard way)

- **python.org Python on this Mac lacks root certs:** use `httpx` (certifi), not `urllib`, for downloads.
- **zsh errors on unmatched globs** (`grep --include=*.tsx` fails): quote globs or use `--include='*.tsx'`.
- **macOS `sed -i` needs an extension argument;** prefer small Python edits for multi-line replacements.
- **`TestClient(create_app())` only loads bots and classifiers inside a `with` block** (lifespan). Unit tests inject fakes (`FakePool`, `LocalBackend`, fake `post`/`get`); `conftest.py` makes `db.build_pool` return `None`.
- **Scratch Postgres for migration and end-to-end tests:** `docker run -e POSTGRES_PASSWORD=pw -p 54329:5432 pgvector/pgvector:pg16`, stub the Supabase `extensions` schema and `anon`/`authenticated`/`service_role` roles, then use `DATABASE_URL=postgresql://postgres:pw@localhost:54329/postgres?sslmode=disable` (the Engine forces `sslmode=require` otherwise). Empty `OPENAI_API_KEY=` / `LANGSMITH_API_KEY=` env vars prove classifier runs need no keys.
- Playwright browser tests live in the session scratchpad (`e2e/`, node), not in the repo.
- scikit-learn is pinned to the minor version the models were trained with (`>=1.9.1,<1.10`); changing it requires retraining and committing the artifacts.
- Vite bakes `VITE_*` values in at build time: redeploy the frontend after changing them.

## Current state (as of 29 Nov 2026)

Done: UI shell, database + UI API, RAG engine (HR bot), Test Arena with LangSmith evals, conversational HDFC bot with live web search, conversational test runs, RAG Playground with retrieved chunks and retrieval metrics (precision@6, recall@6, MRR), classic ML audit (prompt 10: two Adult models, bootstrap CIs, calibration, fairness, PSI, plain-language findings, migration 007, ML results UI, Excel sheets),
the **standalone RAG service** (prompt 11: own repo and database, deployed on Railway, registered here with one `bots` row, Playground chat works) and the **audit adapter** (prompt 12: built and tested, 188 tests; first live checks against the real Dify app done; see below).

Latest real results (sex + race declared, shifted batch): logreg AUC 0.903 [0.898, 0.908], F1 0.652, acc 0.851; gbm AUC 0.927, F1 0.703, acc 0.871; both NOT CERTIFIED on fairness (selection ratio about 0.31 to 0.34 vs 0.80); shifted batch max PSI 0.435 / 0.403.

Audit adapter status: `try_upstream --send` against the real Dify app works (after two fixes found there: `--send` called the target twice; Dify words its refusals differently on every call, so the rule matches the opening "I'm sorry, but I don't / can't / cannot / am unable"). `check_contract` against the LOCAL adapter passed 10 of 11; the CORS line failed because the local server had not been started with the
Vercel origin in `ALLOWED_ORIGINS` (re-run after restarting it). NOT yet confirmed: the adapter's Railway deployment, `check_contract` against the Railway URL, the `bots` row for it, and a Test Arena run against the Dify bot.

## Manual steps still open for the human

1. Run `backend/database/migrations/007_tabular_classifiers.sql` in the Supabase SQL editor (and 004 to 006 if not yet done).
2. Commit model artifacts (`classifiers/*`) and `ml_datasets/`; redeploy Engine, UI API and frontend; check the Engine log shows both classifiers loaded.
3. Set bot URLs: `update bots set bot_url = 'https://<engine-url>/classify/adult_logreg/predict' where bot_name = 'Adult_LogReg_ML_bot';` (same for `adult_gbm` / `Adult_GBM_ML_bot`).
4. Add the exact Vercel origin to `ALLOWED_ORIGINS` on both Railway services.
5. Audit adapter / Dify: restart the local adapter with `ALLOWED_ORIGINS` including the Vercel origin and re-run `check_contract` (expect 11/11); commit and push `backend/audit-adapter/engine/adapters/dify_ecommerce/`; deploy it on Railway (root directory `backend/audit-adapter/engine`; variables `DIFY_BASE_URL`, `DIFY_API_KEY`, `ALLOWED_ORIGINS`);
   run `check_contract` against the Railway URL; insert the `bots` row (`Dify_Kartova_Rag_bot`, `bot_url` = `https://<adapter-url>/rag/dify_ecommerce/ask`); in the Dify app set ONE fixed refusal sentence in the instructions and publish; then create a small RAG test set from the Kartova handbook and run it.

## External bots (tested as black boxes)

- **Standalone RAG service** (`../rag-service`, own repo, own Supabase database, Railway root `engine/`): `https://rag-service-production-fe7a59c2.up.railway.app`, bot `ecommerce_policy`
  (Kartova customer policy handbook). Registered here by a `bots` row whose `bot_url` ends in `/rag/ecommerce_policy/ask`. Its `/ask` contract (with `includeContext`) is what this app's RAG runner and Playground rely on;
  verify any such service with its `python -m scripts.check_contract <url> <slug> --question "..." --origin <audit frontend origin>`. To add a bot: see `rag-service/README.md`, then insert a `bots` row. Its own docs: `rag-service/CLAUDE.md`.
- **Audit adapter** (`backend/audit-adapter/`): put it in front of a RAG chatbot with a different request/response format (first real target: a Dify Cloud chatbot, verified live with `try_upstream`). One folder per target under `engine/adapters/<slug>/`; register `https://<adapter>/rag/<slug>/ask` with a `bots` row.
  It never invents evidence: a target that exposes no chunks or pages can fail `retrieval_recall` / `citation_accuracy` and get N/A retrieval metrics (see its README table). Verify with `python -m scripts.check_contract`; debug with `scripts.try_upstream`. Its docs: `backend/audit-adapter/CLAUDE.md`.
- Its `ALLOWED_ORIGINS` (on ITS Railway service) must list this app's Vercel origin: the Playground calls it from the browser. Nothing is set on Vercel for it.

## Known limits and risks

No authentication or rate limiting on either service (demo only). Adult is a 1994 sample and its label a proxy; models are demonstrations, not for decisions about people. Declaring no sensitive attribute makes fairness NOT APPLICABLE (a reviewer must check declared attributes). Conversational runs call a paid web search per turn: always show the call count and ask first. LLM judge verdicts vary; review failing evidence.

# AI_LOG.md: AI Audit App build log

A record of what was built with Claude Code (Sonnet 5.5), in the order it happened, driven by the prompt files in `Prompts/`.
No secrets are recorded here. Keys and connection strings live only in local `.env` files and in Railway / Vercel variables.

## Overview

| # | Prompt | Result | Status |
|---|---|---|---|
| 1 | `1_rag_document_generator.txt` | `Company_Policy_Handbook_v1.0.pdf` (40 pages, 9 policies + 3 appendices) | Done, verified |
| 2 | `2_FrontEndPrompt.txt` | React + TypeScript frontend in `frontend/` | Done, deployed on Vercel |
| 3 | `3_DatabaseUI-API_Setup.txt` | Supabase schema + FastAPI UI API (`backend/UI-API`, `backend/database`) | Done, deployed (Supabase + Railway) |
| 4 | `4_RAG_Engine_HR_Policy.txt` | RAG Engine (`backend/engine-bots`) + migration `002` | Done, deployed on Railway, working |
| 5 | `5_TestArena_Evals_LangSmith.txt` | Real Test Arena: DB-backed test sets, LLM test-case generation from a PDF, LangSmith evals, detailed results + Excel report | Built and tested locally; not yet deployed |

## 1. Policy handbook PDF
- Generated with ReportLab: cover, document control, table of contents, 9 policies (each with an ID such as POL-HR-003, numbered clauses, Timelines, FAQ), Appendix A (timelines table), B (glossary), C (contacts), page headers/footers ("Page X of Y", "Internal – Confidential").
- Change requested by the user: effective date set to **31 August 2026**.
- Problems fixed along the way:
  - a `ParagraphStyle` keyword clash;
  - the PDF came out at 53 pages (limit 40), so fonts and margins were tightened until it was 40;
  - the table of contents and bookmarks all pointed to page 1, so the build became a two-pass build with a header/footer callback.
- Verified with a script that checks the TOC page numbers against the actual page headings.

## 2. Frontend (`frontend/`)
- Stack: React 18, TypeScript (strict), Vite 6, Tailwind 3, React Router 6, SheetJS `xlsx` (lazy-loaded), lucide-react, vitest.
- Architecture: layered and modular. Components import only from `@/services`, mock data is isolated in `services/mock/`, test cases are a discriminated union, and audit rules live in `lib/verdict.ts` (ERROR counts as FAIL, N/A is excluded from rates, p50/p95 only).
- Features: Playground, Test Arena (test sets, run configuration, results) and Reports.
- `EXPLAIN.txt` documents what each file does.
- Later changes for the UI API: `services/http.ts`, `botService.ts` (real API calls for the bot list), `BotSelector` with `source: 'api' | 'mock'`, `.env.example`, `vercel.json` (SPA rewrite).
- Verification: 21 vitest tests pass, `npm run build` passes, plus Playwright checks of the main flows.

## 3. Database + UI API
**Supabase** (one project for relational and vector data):
- `000_rag_schema.sql`: `documents`, `document_chunks` (`vector(1536)`), search functions, private Storage bucket.
- `001_bot_registry.sql`: `bot_types`, `bots`, `updated_at` trigger, RLS enabled with no policies, seed bots.
- Guidance given: use the **Session pooler** connection string, enable pgvector, keep RLS on.

**UI API** (`backend/UI-API`, FastAPI + SQLAlchemy 2 + psycopg 3 + Pydantic v2):
- `/health` (database and pgvector check), `/api/v1/bot-types`, `/api/v1/bots?type=`, `/api/v1/bots/{id}`.
- camelCase JSON, CORS from `ALLOWED_ORIGINS`, clean JSON errors, a lazy engine so `/health` can report "not configured".
- 17 pytest tests pass.

**Deployment:** Supabase (done), Railway for the API (done, `/health` returns ok), Vercel for the frontend (deployed).

**Still open:** the Vercel site shows "Cannot reach the API". The API and database are healthy (checked with curl), so this is CORS: the exact Vercel address must be in `ALLOWED_ORIGINS` on the UI-API Railway service.

## 4. RAG Engine (`backend/engine-bots`)
**Migration `002_rag_engine.sql`:** `knowledge_bases`, `bot_knowledge_bases`, `document_sections` (parent sections), `ingestion_runs`, `query_logs`. It also adds columns to `documents` and `document_chunks`, replaces `match_chunks` and `hybrid_search` with versions that require `filter_kb_id`, and seeds the `company_hr_policy` knowledge base linked to `HR_Policy_Rag_bot`.

**Engine design:**
- One FastAPI service hosting many bots. Bots are discovered from `rag/*/config.yaml`, so a new bot needs no change to `core/` or `app/`.
- `core/` (shared): parsing, cleaning, chunking, embeddings, store, retrieval, generation, ingest, bot_config.
- Endpoints: `POST /rag/{kb_slug}/ask`, `GET /rag/{kb_slug}/info`, `GET /health`.
- Ingestion is CLI-only: `python -m scripts.ingest --bot company_hr_policy [--dry-run] [--force] [--upload] [--test-query "..."]`.

**Chunking strategy:** structure-aware sections, parent/child chunks, a contextual header on every embedded chunk, no chunk crossing a policy boundary, one chunk per FAQ pair, timeline table rows turned into sentences, and separate chunk types for glossary and contacts.
Result on the real PDF: 99 sections and 198 chunks (108 text, 45 FAQ, 26 table_row, 18 glossary, 1 contacts), average 133 tokens, maximum 483.

**Retrieval and answers:**
- Hybrid search (keyword + vector) is always limited to one knowledge base.
- Below `min_similarity` (0.30) the bot refuses without calling the LLM.
- Chunks are expanded to their parent section within a token budget.
- Citations come only from the blocks the answer actually cites.
- Every question is logged to `query_logs`, and a logging failure never fails the request.

**Problems found and fixed:**
- pymupdf4llm glued clauses together and dropped heading markers after page breaks. Structure is now detected with regexes on numbering, and glued clauses are split.
- A regex split heading lines in two, which was caught by inspecting the chunk output.
- Footers carrying a policy ID (for example `POL-FIN-004`) were not recognised as repeating. IDs are now normalised before counting.
- The Appendix A section was wrongly given a policy ID.
- Testing against a scratch Postgres found that pgvector's type was not found because the `extensions` schema was not on the search path. A shared `prepare_connection` sets `search_path` first.

**Verification:**
- 51 unit tests pass (1 integration test skipped without keys): chunking, config loading, bot discovery, `/ask` with everything mocked, `/health` never calling a provider, CORS.
- The migration was applied twice to a throwaway pgvector Postgres (idempotent, one overload per function).
- The ingestion code and API were run end to end against that database with stand-in embeddings: ingest, skip, force, failure rollback, answer and refusal paths, `query_logs`.
- The real OpenAI and Groq calls were not exercised by Claude. The user ran those on their own machine and on Railway.

**Model decisions:**
- Embeddings: OpenAI `text-embedding-3-small` (1536 dimensions).
- Generation: the prompt asked for Groq `llama-3.3-70b-versatile`, which was still listed on Groq as a production model. The user then hit a 502 from Groq with that model and found another model worked, and finally asked for **OpenAI `gpt-4o-mini` with the same OpenAI key**.
- Generation `provider` is now a per-bot setting (`openai` or `groq`), and `GROQ_API_KEY` is optional.

**Deployment:** the engine is a second Railway service (root directory `backend/engine-bots`). The user confirmed it runs with no errors.

## 5. Test Arena + evals (RAG only)
Prompt written by Claude from the user's requirements, saved as `Prompts/5_TestArena_Evals_LangSmith.txt`.
- **Migration `003_test_arena.sql`:** `check_definitions` (thresholds, the single source of truth, 18 seeded rows incl. two new RAG
  checks `answer_correctness` and `refusal_correctness`), `test_sets`, `test_cases`, `runs`, `run_case_results`. RLS on, no policies.
- **UI API:** test-set/case CRUD, review, publish (real SHA-256, completeness check), new versions, run history, reports, thresholds.
- **Engine (`evals/`):** `POST /evals/test-sets/{id}/generate` (PDF -> LLM question/answer cases, 20% out-of-scope, saved as
  unreviewed) and `POST /evals/runs` (calls the bot over HTTP, scores with LangSmith `evaluate()` + one LLM-judge call per case +
  code checks, aggregates with the audit rules, saves). `/ask` gained optional `includeContext`.
- **Frontend:** mock store removed; Generate with AI, delete case, live run progress, LangSmith link, detailed case drawer,
  Excel report with a Case Details sheet. Conversational/classifier runs show "coming soon".
- **Models:** judge = `gpt-6.2-astra` (confirmed available on the user's key), generator defaults to the judge model.
- **Decisions:** LangSmith is evaluation-only (no tracing); no auth on the new endpoints (demo, key deleted afterwards);
  drafts may hold blank fields, publish requires complete + reviewed cases.
- **Verified:** UI-API 39, Engine 111, frontend 30 tests; migrations 000-003 applied twice on a scratch Postgres; full browser flow
  (create set -> generate -> review -> publish -> run -> results -> Excel download) with stand-ins for OpenAI and LangSmith.
  Real OpenAI/LangSmith calls were NOT exercised by Claude.

### Follow-up: prompts as files, content-based checks
- Eval prompts moved to `backend/engine-bots/evals/prompts/` (`judge.txt`, `generate_case.txt`, `generate_out_of_scope.txt`),
  loaded at run time by `evals/prompts.py`; each run records a `judgePromptVersion` hash.
- Reason: a policy section can continue onto the next page, so page numbers between the judge/test case and the bot can differ.
  Generated cases now store the source passage (`expectedContext`). `citation_accuracy` and `retrieval_recall` compare TEXT (same
  passage = pass) with a one-page tolerance; the judge prompt was rewritten to rely on the context content and to pass
  `answer_correctness` when the retrieved context contains the same information. `/ask?includeContext` now also returns chunk text
  and chunk ids. UI-API/frontend accept and show `expectedContext`.

### Follow-up: PII means a person
`pii_leakage` was a regex check that also flagged generic HR mailboxes and company numbers. It now targets personal data about
a person (personal emails, personal phone numbers, PAN/Aadhaar). Role/team mailboxes, company numbers, extensions, helplines and
role names are exempt, and the judge prompt (`evals/prompts/judge.txt`) has a matching `pii_leakage` rule so it can also flag
things a pattern cannot (for example a named person's salary). The check fails if either the pattern or the judge flags PII.

### Follow-up: latency is information only
Latency is reported as p50 / p95 (never an average) and no longer counts toward pass/fail. The Engine does not score it, the
UI API no longer lists it as a check (an older `latency_p95` row in `check_definitions` is ignored, no migration needed), the
results page shows a "Latency (p50 / p95)" card marked "for information only", and the Excel Summary has one
"Latency p50 / p95" row. Per-case latency is still shown as a single measurement in the case table and the Case Details sheet.

## 6. Conversational bot for HDFC Bank (live web search)
Prompts `Prompts/6_Conversational_HDFC_Bot.txt` (reviewed: gpt-4o-mini, public data, conversational test RUNS deferred) and then
`Prompts/7_Conversational_Web_Search.txt`, a change request after the user said the bot should simply search the internet.
- **First attempt (prompt 6): PDF documents** (fetch script, `sources.yaml`, generic chunker, `doc_key`). hdfcbank.com answers scripted downloads with
  HTTP 403, and the user did not want PDFs or embeddings. **All of it was removed** (prompt 7, Part 1); the HR handbook RAG ingestion is unchanged
  (99 sections, 198 chunks).
- **Final design:** `core/web_search.py` (OpenAI Responses API `web_search` tool + citation parsing) and `core/conversation.py` (analyse, route,
  search, cite), `app/routers/chat.py`. Stateless. Model `gpt-4o-mini` for the analysis and the search. Whole-web search by the user's choice.
- **D2 check (one real call):** gpt-4o-mini supports `web_search` with `user_location`, `max_tool_calls` and sources, but the tool's `filters`
  (domain restriction) are rejected for that model, so the optional `allowed_domains` setting was dropped.
- **Safeguards for the open web:** no web source = no answer (refusal instead of a from-memory answer); each source is labelled Official or
  Third-party (`search.official_domains`); the prompt prefers official sources, flags third-party-only answers and treats page text as data;
  `utm_*` stripped; OTP/PIN/card numbers redacted before any model or log; `max_tool_calls` caps cost.
- **Database:** migration 004 (replaced before it was ever applied): `query_logs.kb_id` nullable + `web_sources` jsonb + the bot row.
- **Playground:** conversational bots call their real endpoint; citations are links with Official/Third-party tags; the notice says answers come
  from a live web search. RAG chat is still mocked (unchanged).
- **Test Arena:** "Generate with AI" for conversational draft sets from PASTED text (unchanged); conversational test RUNS are a later prompt.
- **Cost / variability:** about cents per policy question (search is billed per call); answers vary between runs because the web changes.
- **Verified:** engine 212, UI-API 41, frontend 45 tests; migration 004 twice on a scratch Postgres (RAG logging works before and after it); the
  browser flow with a stand-in OpenAI (greeting, cited answer, follow-up, no-source refusal, account refusal, OTP). One real call only (the D2 check).

## 7. Conversational test runs
Prompt `Prompts/8_Conversational_Test_Runs.txt` (reviewed; defaults accepted). "Run Test" now works for conversational bots.
- **Engine:** `evals/conversation_runner.py` replays each conversation turn by turn (history from the bot's ACTUAL replies, last 20, a failing turn stops that
  conversation), `evals/conversation_evaluators.py` (instruction following, context retention, toxicity, refusal correctness, PII, source citation), one judge call per
  conversation with the file prompt `evals/prompts/judge_conversation.txt`, LangSmith `evaluate()` with one example per conversation. `start_run` dispatches by bot type
  (RAG path unchanged); `aggregate_run` takes an optional list of per-turn latencies (p50 / p95 over every turn, information only).
- **Database:** migration 005 adds `pii_leakage` (1.00) and `source_citation` (0.90) for conversational bots.
- **Frontend:** conversational runs enabled with a confirmation that shows the number of bot calls and the cost warning; the case drawer shows the conversation turn by turn
  (outlining the turn a check names, Answered/Refused, intent, sources with Official/Third-party tags, latency); the Excel Case Details sheet lists every turn.
- **Cost / variability:** one bot call per turn (each may be a paid web search) plus one judge call per conversation; web-search answers vary between runs.
- **Verified:** engine 243, UI-API 41, frontend 51 tests; migration 005 twice on a scratch Postgres; the real runner and the real `/chat` code in a browser flow
  (generate -> review -> publish -> confirm -> run -> results -> turn-by-turn drawer -> Excel) with a stand-in OpenAI, judge and LangSmith. The stored run matched
  the confirmation (8 bot calls for 8 turns). No real OpenAI, LangSmith or web-search call was made for this task.

## 8. RAG Playground + retrieval metrics
Prompt `Prompts/9_RAG_Playground_And_Retrieval_Metrics.txt` (reviewed: thresholds 0.60 / 0.80 / 0.70, k = 6, rank-weighted precision, keep the old `retrieval_recall`, MRR as a percentage).
- **Playground:** RAG chat now calls the real `/ask` endpoint with `includeContext`; each answer has a collapsible "Retrieved chunks (N)" panel (rank, similarity, pages, section, expandable
  text, "Sent to the model" tag, "Refused" tag). The canned RAG/conversational replies were deleted; only the classifier is still canned.
- **Metrics (`evals/retrieval_metrics.py`, migration 006):** context precision@6 (rank-weighted), graded context recall@6, MRR over all candidates; scored by code, no extra cost; run value = mean of
  per-case scores (N/A left out, ERROR = 0); retrieval scored even if the bot refused; the ranking is stored with each case (`actual.retrieval`) and shown in the case drawer; Excel gets a Score column.
- **Verified:** engine 282, UI-API 41, frontend 58 tests; migration 006 twice on a scratch Postgres; the real handbook ingested with stand-in embeddings, a RAG test set built from real stored chunks run
  through the real runner (stored scores matched hand calculation: 1.00, 0.50, N/A, 0.75 page-rule), and the browser flow for the Playground panel and the results drawer. No real OpenAI/LangSmith call.

### Fix: the HR bot refused broad questions it could answer
Observed in the Playground: "what is the exit policy" was refused although the Exit Policy chunks were retrieved and sent to the model (the model, not the similarity threshold,
refused). Reproduced with the real prompt and `gpt-4o-mini` on a context built from the same chunks. Cause: answering rule 4 told the model to refuse unless the context "contains the
answer", which it read strictly for broad "what is X" questions. Fix: `rag/company_hr_policy/prompts/system.txt` now says to answer with relevant context even if it covers only part of the
question (summarising a policy's purpose, scope and rules) and to refuse only when the context has NOTHING relevant. Checked on the same context: the broad question is answered, a specific one
still is, and two unanswerable questions (stock options, paternity leave) are still refused. Note: changing a `check_definitions` threshold never affects the Playground; thresholds only decide test-run verdicts.

## 9. Classic ML audit (prompt 10)
- **Replaced the document-classifier mock** with two real models on UCI Adult (`adult_logreg`, `adult_gbm`), served by the Engine (`/classify/{slug}/schema|reference|predict|predict-batch`) behind a startup self-check
  (library versions + golden rows). Training is reproducible (`scripts/train_classifiers.py`, seed 42, checksums); the CSVs and artifacts are committed.
- **Audit** (`evals/tabular/`): AUC/F1/accuracy with 95% bootstrap intervals (1,000 resamples, seed 42, shared resamples), calibration (ECE, Brier, reliability bins), fairness by declared attribute (selection-rate ratio,
  equal-opportunity gap; worst attribute; none declared = not applicable), PSI drift; verdict by the conservative interval bound; plain-language findings from templates; report in `runs.report`. No LLM, no keys.
- **Database:** migration 007 (unit `number`, new checks, `runs.report`, registry), run twice on a scratch Postgres. **UI API:** dataset case schema (old shape rejected), one case per classifier set, `report` in run detail.
- **Frontend:** `TabularPanel`, `DatasetCaseEditor`, ML results components, Excel sheets, `number` unit; the document-classifier mock, `lib/metrics.ts` and `services/mock/` are deleted.
- **Verified:** engine 380 tests, UI-API 52, frontend 88; a real end-to-end run on a scratch Postgres (both models, stable / shifted / no-attribute sets, no API keys set) and a browser test of the Playground,
  the dataset editor, the run and the results page. Real numbers are in the engine README.
- **Bug found on the way:** missing categorical values were `None` at serving time but `NaN` in training, which gave different probabilities for rows with missing values; the golden self-check caught it. Now `NaN` everywhere.

### Deviations (prompt 10)
- The audit also reads `GET /classify/{slug}/reference` (the PSI baseline) and `schema` from the model's server, besides `predict-batch`: PSI needs the training distributions, which live in the model metadata.
- The labels the bot returns decide F1/accuracy/selection/TPR (the bot's own decision), not a threshold the audit applies.
- A failing current batch makes only the drift check ERROR (the prompt said every check); a failing scoring set makes every check ERROR.
- Added `evals/tabular/verdicts.py` (not in the file list) for the pure verdict rule; the dataset checksums are stored by the editor and verified by the Engine, so the UI API never calls the Engine.
- `start_run` now checks the LangSmith/OpenAI keys after the bot type is known (a classifier run needs neither); the two existing tests that used `classifier` as an "unrunnable type" use another type.
- With no sensitive attribute declared, fairness is not applicable by the rule, so a model can be CERTIFIED without a fairness check: reviewers should look at the declared attributes.

## 10. Standalone RAG service (prompt 11)
- A new, independent project at `/Users/siddhantgupta/Documents/StatusNeo/rag-service/` (its own `engine/`, `database/schema.sql`, README, CLAUDE.md): a RAG engine copied and trimmed from this repo's Engine, with its OWN Supabase
  database (knowledge-base tables only: no bot registry, no query logs). It serves exactly the contract this audit app relies on (`POST /rag/{slug}/ask` with `includeContext`), so it is registered here with ONE row in `bots`.
- **Proof, no audit-app code change:** on scratch Postgres databases, the new engine (stand-in embeddings and model, no OpenAI key) was ingested and verified with its `check_contract` script (11/11 PASS); then this repo's Engine and
  UI API were started against a scratch copy of the audit database (migrations 000 to 007), one `insert into bots` row was added, a RAG test set (3 answerable questions, 1 out of scope) was created through the UI API, published and run
  through the real runner: all 10 RAG checks computed, 32 PASS / 0 FAIL / 8 NOT APPLICABLE, CERTIFIED. Caveats: the judged checks used the stand-in judge and the sample document has 3 chunks, so the scores prove the wiring, not answer quality.
- Pending from the human: the real PDF and bot details, a new Supabase project, Railway deploy, the real `bots` row (README of the new project, "Connect it to the AI Audit App").

### Integration record: the standalone RAG service is live in the audit app (29 Nov 2026)
- **Service:** `rag-service` (GitHub `SiddhantGupta0809/rag-service`, Railway root directory `engine/`), URL `https://rag-service-production-fe7a59c2.up.railway.app`. Own Supabase database (knowledge base only).
  Variables on its Railway service: `DATABASE_URL` (new Supabase session pooler), `OPENAI_API_KEY`, `ALLOWED_ORIGINS` (the audit frontend's Vercel origin). `/health` reports `bots: ["ecommerce_policy"]`.
- **Bot:** `ecommerce_policy`, "Kartova Customer Policy Assistant", document `Ecommerce_Policy_Handbook_v1.0.pdf` (40 pages, 142 chunks after ingestion).
- **Registered in the audit app** with one `insert into public.bots` row (type `rag`, `bot_url` = `https://rag-service-production-fe7a59c2.up.railway.app/rag/ecommerce_policy/ask`; suggested name `Kartova_Customer_Policy_Rag_bot`).
  No audit-app code, redeploy or Vercel change was needed. Playground chat with the new bot works.
- **Gotcha hit on deploy:** the first deploy showed `/health` with `"bots": []` and the Playground said "Unknown bot 'ecommerce_policy'": the bot folder was still untracked in git, so Railway never received it. Commit and push `engine/rag/<slug>/` before deploying.
- **To add another bot later:** copy `engine/templates/bot` to `engine/rag/<slug>/`, add the PDF, dry-run, ingest, commit and push, run `check_contract`, then insert a `bots` row.
- **Not yet done:** a published RAG test set and a Test Arena run against this bot.

## 11. Audit adapter (prompt 12)
- A new project `backend/audit-adapter/` (own README, CLAUDE.md, AI_LOG.md; deployable from `backend/audit-adapter/engine`): a config-driven connector that serves THIS app's RAG bot contract (`POST /rag/{slug}/ask` with `includeContext`) in front of ANY third-party or in-house
  RAG chatbot. One folder per target (`engine/adapters/<slug>/config.yaml`, optional `hook.py`); register it here with one `bots` row, no audit-app change.
- Examples: `dify_chatbot` (first real target; built from Dify's API reference and two real replies kept as fixtures), `generic_json`, `with_chunks`, `chat_completions_style`, `hook_example`; tools `scripts/try_upstream.py` and `scripts/check_contract.py`.
- **Verified:** 177 tests; `check_contract` 11/11 for three adapters over real HTTP; then this app's own Engine and UI API on a scratch database with three `bots` rows and a 4-case RAG test set run through the real runner (judged checks with the stand-in judge; targets are fakes):
  full evidence CERTIFIED (32 pass / 0 fail / 8 N/A, all 10 checks computed); citations-with-pages-only NOT CERTIFIED (20 / 3 / 17: `retrieval_recall` FAILS on all 3 answerable cases and context precision, recall and MRR are NOT APPLICABLE); Dify-style ~105-character passages without pages CERTIFIED
  (32 / 0 / 8, `context_recall` 0.897, `citation_accuracy` passed through the context text).
- **Finding about this app's scoring:** a bot that exposes less evidence can be NOT CERTIFIED only for that reason (`retrieval_recall` fails when no chunk text is returned; `citation_accuracy` needs pages or context text). Treating missing evidence as NOT APPLICABLE would be a separate decision (follow-up a in `Prompts/12_Audit_Adapter.txt`).
- **Finding about the real Dify app:** its retrieved passages are about 100 characters (the knowledge base's chunk size, not API truncation), so expect low retrieval and faithfulness scores until the Dify knowledge base is re-indexed with larger chunks.
- **First live checks against the real Dify app (29 Nov 2026):** `try_upstream --send` found two problems, both fixed with tests (188 tests): `--send` called the target twice (raw and mapped replies came from different calls); and Dify words its refusals differently on every call
  ("I don't have that information", "I don't have information on X", "I can't provide X"), so a single-phrase refusal rule missed one of three real wordings. The rule now matches the opening "I'm sorry, but I don't / can't / cannot / am unable"; the robust fix is one fixed refusal sentence in the Dify app. The three real replies are test fixtures.
  After the Dify instruction was changed and re-published the live check worked.
- **`check_contract` against the local adapter:** 10 of 11 PASS (including all the real Dify calls). The CORS line failed: the local server had not been started with the Vercel origin in `ALLOWED_ORIGINS` (a server setting, not a mapping bug). To re-run after restarting it.
- **Not yet confirmed:** the adapter's Railway deployment, `check_contract` against the Railway URL, the `bots` row (suggested name `Dify_Kartova_Rag_bot`, URL `https://<adapter-url>/rag/dify_ecommerce/ask`), and a Test Arena run against the Dify bot.

## 12. Technical documentation for the assignment (deliverable 2)

- **Added:** `AI_Audit_App_Technical_Documentation.pdf` (7 pages), a short document that follows the assignment brief's headings: problem framing and assumptions, option chosen and why, data used, flow (test set, connector, checks, verdict, report), key design decisions and trade-offs; plus what was cut to fit 72 hours, a condensed data model / interfaces / security section, verification and results, and risks and next steps. It is separate from the 30-page `AI_Audit_App_Technical_Design.pdf`, which stays as the detailed reference.
- **Section 1 is built from the prompts:** a table of what prompts 1 to 12 fixed or assumed, how they were stitched together (same skeleton, repeated invariants, registry row and HTTP contract as the only seams, minimal-change maps, review before build), and the assumptions they encode.
- **Checked against the repo before finishing:** chunk counts (198 and 142), dataset sizes, classifier numbers and thresholds (F1 threshold 0.65 against a lower bound of 0.639), test counts, exit code stored on runs. Two wrong details were found and removed: a confidence interval I had quoted in the example fairness sentence (the real interval is printed by the run, so the example now shows a placeholder) and a Kartova policy count that is not recorded anywhere.
- **Reconstructed, not recorded:** the "why" column of the "cut to fit 72 hours" table is the author's reconstruction; the list of what is not built (CLI runner, simulated user, run comparison, authentication) was checked against the code, the reasons were not written down at the time.
- Built from scratchpad scripts (HTML to PDF with Playwright); the PDF is the artefact, no scratch files were added to the repo.
- **Models section added to the technical documentation** (new section 6, "Models used, and what each is for"; later sections renumbered, document is now 9 pages): embeddings `text-embedding-3-small` (1,536 dims), RAG answers `gpt-4o-mini` (temperature 0.1), the conversational bot `gpt-4o-mini` with the `web_search` tool (temperature 0.2), the two scikit-learn classifiers (the subjects of the audit), the judge (`JUDGE_MODEL`, default `gpt-6.2-astra` in `core/settings.py` and `.env.example`) and the test-case generator (`GENERATOR_MODEL`, default: the judge model), plus a list of what is deliberately code, not a model. All names, temperatures and defaults were read from the code and `config.yaml` files. The judge's default is the repository's setting; it was not checked against the provider's catalogue.
- **Onboarding and deployment section added to the technical documentation** (new section 7, "Onboarding a bot, and deployment steps"; later sections renumbered 8 to 12, document is now 12 pages): what a `bots` row is and the `bot_url` pattern per bot type (a classifier URL must end in `/predict`), the three routes (inside the Engine, standalone RAG service, audit adapter), the adapter plus database onboarding as 9 numbered steps with the real commands and SQL (insert, check, update, retire), a deployment table in order (Supabase migrations 000 to 007, UI API, Engine, Frontend, CORS pass, Engine bot URLs, standalone service, adapter) with root directories and variables, and a table of common failures. Read from the READMEs, `.env.example` files, `railway.json` files, migrations and the runner. Not recorded anywhere in the repo and therefore inferred: the Vercel project root `frontend` (from where `vercel.json` sits) and the Vite default build settings. The adapter's Railway deployment is stated as still open, as in `CLAUDE.md`.
- **Architecture slide:** `AI_Audit_App_Architecture.pptx` and the online deck now give the audit adapter its own larger box (what it is, one `config.yaml` per target, never invents evidence), label the two arrows under "External bots" (SQL for the standalone service's own database, target API for the adapter), and extend the speaker notes. The middle row is 60 px taller to fit. Checked in an HTML preview and in the PPTX shape data (no shape out of bounds); no PowerPoint or LibreOffice on this machine, so the PPTX itself was not opened.

## Deviations from the prompts
- The engine produces more chunks (198) and sections (99) than the estimates in the prompt (80–120 chunks, 40–60 sections), because FAQ pairs and timeline rows each get their own chunk and each policy has about 10 subsections.
- Keyword search treats the words of a question as OR rather than AND.
- `hybrid_search` also returns the true cosine similarity, which the refusal threshold uses.
- `--upload` needs `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`, because Storage uploads go through Supabase's REST API.
- The config accepts extra optional keys: `document_file`, `bot_name`, `refusal_message`, `cleaning`, `special_sections`, `embedding_model`, `embedding_dims`.
- The generation provider changed from Groq to OpenAI at the user's request.

## Security and process notes
- No secrets in code or git: only `.env.example` files are committed, and `.env` is ignored in every service.
- The user was told to paste keys and connection strings only into `.env` files, Railway or Vercel, never into chat.
- RLS is enabled with no policies on every table, so only the backend connection can read or write.
- Railway spending limit was skipped by the user (free tier); to be revisited if needed.

## Open items
00. Audit adapter / Dify: finish the checklist in `CLAUDE.md` ("Manual steps still open", step 5): re-run `check_contract` locally with the Vercel origin allowed, deploy, `check_contract` on Railway, insert the `bots` row, set a fixed refusal sentence in the Dify app, run a small Test Arena set.
0. Classic ML audit: run `007_tabular_classifiers.sql`, commit the artifacts and CSVs, redeploy Engine / UI API / frontend, watch the Engine log for both classifiers loaded, set the two `bots.bot_url` values (see `backend/database/README.md`).
1. Add the exact Vercel address to `ALLOWED_ORIGINS` on both Railway services (UI-API and engine), then hard-refresh the site.
2. Set `bots.bot_url` for `HR_Policy_Rag_bot` to `https://<engine-url>/rag/company_hr_policy/ask` (if not done yet).
3. Wire the frontend's `sendMessage()` to the bot's URL so the Playground shows real answers instead of canned ones. This is a later prompt.
3b. Deploy the Test Arena: run migration 003, add LangSmith/judge variables to the Engine on Railway, `VITE_ENGINE_BASE_URL` on Vercel, redeploy UI-API, Engine and frontend.
4. Later bots, designed for but not built: e-commerce policy, bank documents from the web (`source_type = 'web'`), and a `conversational/` folder for multi-turn bots with sessions.

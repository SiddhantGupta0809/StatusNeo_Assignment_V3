# Database (Supabase Postgres + pgvector)

One Supabase project holds **all** app data in the `public` schema: relational tables
(bot registry now; test sets, runs and reports later) and the RAG vector tables.
Plain numbered SQL files, no migration framework yet. Every file is idempotent (safe to run twice).

```
database/
└── migrations/
    ├── 000_rag_schema.sql      vector: documents, document_chunks, match_chunks(), hybrid_search(), storage bucket
    └── 001_bot_registry.sql    relational: bot_types, bots, updated_at trigger, RLS, seed data
```

## How to run

Supabase Dashboard -> **SQL Editor** -> New query -> paste and run, in this order:

1. `000_rag_schema.sql`
2. `001_bot_registry.sql`

The two files are independent, so either order works, but keep the numbers as the convention.
Enable the extension first if you like: Database -> Extensions -> `vector`.

## Verify

```sql
select table_name from information_schema.tables where table_schema = 'public' order by 1;
-- expected: bot_types, bots, document_chunks, documents

select extversion from pg_extension where extname = 'vector';
-- expected: a version number

select b.bot_id, b.bot_name, t.code, b.bot_url
from bots b join bot_types t using (bot_type_id) order by b.bot_id;
-- expected: 6 bots (one with a NULL bot_url)

select tablename, rowsecurity from pg_tables where schemaname = 'public' order by 1;
-- expected: rowsecurity = true on all four tables
```

## Conventions

- snake_case in the database, camelCase in the API's JSON (converted in the UI API).
- Row Level Security is enabled with **no policies** on every table. Only the backend's
  Postgres connection (the table owner) can read/write; the public Supabase API cannot.
- Table names are kept distinct from the RAG tables. `001` never touches `documents`,
  `document_chunks`, `match_chunks` or `hybrid_search`.
- Functions/stored procedures live in the migration that owns them (`set_bot_registry_updated_at`
  in `001`, the search functions in `000`).

## 007_tabular_classifiers.sql (classic ML audit)

Run after 003 and 006. Idempotent. (1) Lets `check_definitions.unit` be `number` (plain value, 3 decimals: ECE, PSI, fairness measures); the old constraint is found by its definition and replaced.
(2) Adds `runs.report jsonb`, the full classifier audit report (null for RAG and conversational runs). (3) Classifier checks: `accuracy` becomes >= 0.82 (only if it still has the original 0.85,
so an edited threshold is kept), and `auc` >= 0.85, `f1` >= 0.65, `calibration_ece` <= 0.05, `selection_rate_ratio` >= 0.80, `equal_opportunity_gap` <= 0.10, `drift_psi` <= 0.25 are added;
`precision_macro`, `recall_macro` and `f1_macro` are switched off (kept for history). (4) Registers `Adult_LogReg_ML_bot` and `Adult_GBM_ML_bot` (placeholder URLs) and deactivates the two placeholder
document-classifier bots. A classifier test set in the old document format is left untouched; the app shows it as not runnable.
Verify: `select c.check_id, threshold, unit, c.is_active from check_definitions c join bot_types t using (bot_type_id) where t.code = 'classifier' order by c.is_active desc, position;`
Then set the URLs: `update bots set bot_url = 'https://<engine-url>/classify/adult_logreg/predict' where bot_name = 'Adult_LogReg_ML_bot';` (same for `adult_gbm` / `Adult_GBM_ML_bot`).

## 006_retrieval_metrics.sql (RAG retrieval metrics)

Run after 003. Adds `context_precision` (0.60), `context_recall` (0.80) and `mrr` (0.70) to `check_definitions` for RAG bots (scored per question, reported as the mean).
Idempotent. Verify: `select check_id, threshold from check_definitions c join bot_types t using (bot_type_id) where t.code = 'rag';` (11 rows; `latency_p95` is ignored).

## 005_conversation_checks.sql (conversational test runs)

Run after 003. Adds the conversational checks `pii_leakage` (1.00) and `source_citation` (0.90) to `check_definitions`. Idempotent.
Verify: `select check_id from check_definitions c join bot_types t using (bot_type_id) where t.code = 'conversational';` (7 rows; `latency_p95` is ignored).

## 004_conversational_bot.sql (conversational web-search bot)

Run after 002. Makes `query_logs.kb_id` optional (a web-search bot has no knowledge base), adds `query_logs.web_sources` (jsonb: the web sources an
answer used) and seeds the bot `HDFC_Bank_Conversational_bot`. Idempotent. Then set the bot's `bot_url` to
`https://<engine-url>/chat/hdfc_bank_policies/messages`. (RAG query logging keeps working before and after this migration.)

## 003_test_arena.sql (Test Arena)

Run after 001 (and 002). Creates `check_definitions` (the pass/fail thresholds, seeded with 18 rows), `test_sets`,
`test_cases`, `runs` and `run_case_results`; RLS on, no policies. Verify: `select count(*) from check_definitions;` -> 18.

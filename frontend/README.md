# AI Audit App – Frontend

A React + TypeScript web app for testing, evaluating and certifying three kinds of AI systems:
**RAG Chatbot**, **Conversational Chatbot** and **Document Classifier**.

> **Playground bot data is real**: bot types, bots and endpoint URLs come from the UI API (`backend/UI-API`, backed by Supabase).
> Everything else (chat replies, Test Arena, Reports) is still mocked in `src/services/mock/` and designed to be swapped for real endpoints.
>
> **Configuration:** copy `.env.example` to `.env` and set `VITE_API_BASE_URL` (e.g. `http://localhost:8000`). Vite bakes it in at build time, so on Vercel set it and redeploy.

## Setup

```bash
npm install && npm run dev      # http://localhost:5173
npm run build                   # type-check + production build
npm run typecheck               # tsc --noEmit
npm test                        # vitest (audit rules, metrics, mock-data coverage, xlsx export)
```

Requires Node 18+. Stack: React 18, TypeScript, Vite, Tailwind CSS (shadcn/ui-style components written in `src/components/ui`), React Router, SheetJS (`xlsx`, loaded on demand), lucide-react icons.

## Screens

| Route | Screen |
|---|---|
| `/playground` | Chat with a RAG/Conversational bot (typing indicator, citations, latency) or classify a document (label, confidence, top-3) |
| `/test-arena/test-sets` and `/:id` | 2a Test Set Management: list, review, publish, version |
| `/test-arena/run` | 2b Run Configuration: bot type → bot → published test set, checks, run with progress |
| `/test-arena/results/:runId` | 2c Results & Verdict: banner, check summary, latency, confusion matrix, per-case table, case drawer |
| `/reports` | Past runs with search, filters and **.xlsx** download |

## Folder structure

```
frontend/
├── index.html, vite.config.ts, tailwind.config.js, tsconfig.json, package.json
├── EXPLAIN.txt                      High-level explanation of every file
└── src/
    ├── main.tsx / App.tsx           Entry point and route table
    ├── types/                       Shared TypeScript types (the contract with the backend)
    ├── config/                      thresholds.config.json, bot-type labels, classifier labels
    ├── services/                    THE data layer. Components only import from here
    │   ├── index.ts                 Public surface (swap implementations here)
    │   ├── *Service.ts              Typed async functions (bots, chat, test sets, runs, reports, thresholds)
    │   └── mock/                    Mock data + run builder. Only services may import this folder
    ├── lib/                         Pure helpers: audit-rule maths, metrics, formatting, Excel export
    ├── hooks/                       useAsync (loading / error / reload)
    ├── components/
    │   ├── ui/                      Generic primitives (Button, Badge, Select, Drawer, Table, …)
    │   ├── common/                  App-aware pieces (VerdictBadge, BotSelector, empty/loading states)
    │   └── layout/                  AppShell (sidebar + mobile menu)
    └── features/                    One folder per screen area
        ├── playground/
        ├── test-arena/{test-sets, run-config, results}/
        └── reports/
```

Rules of the architecture: components never import from `services/mock`; screens never talk to each other except through routes and services; bot-type differences live in small per-type components (`editors/`, `results/details/`) selected by the `botType` discriminant.

## Where to change thresholds

Edit **`src/config/thresholds.config.json`**, keyed by bot type (`rag`, `conversational`, `classifier`). Each check has `id`, `label`, `description`, `comparator` (`gte` / `lte`), `threshold` and `unit` (`ratio` or `ms`). Run Configuration and the mock run builder both read it, so changes show up everywhere. In production `getThresholds()` will fetch the same shape from the backend.

## Mock service functions (hand-off to the backend team)

All functions live in `src/services/` and are re-exported from `src/services/index.ts`. Types are in `src/types/`. The HTTP mapping shown is a suggestion.

| Function | Suggested endpoint | Request | Response |
|---|---|---|---|
| `getBotTypes()` | **live:** `GET /api/v1/bot-types` | – | `BotTypeInfo[]` `{id,code,name,description}` |
| `getBots(botType?)` | **live:** `GET /api/v1/bots?type=` | `BotType?` | `Bot[]` `{id,name,type,description,endpointUrl\|null}` |
| `getBot(botId)` | **live:** `GET /api/v1/bots/{id}` | id | `Bot` (404 → "Bot not found") |
| `getMockBotTypes()` / `getMockBots()` / `getMockBot()` | mock only | – | Used by Test Arena until it is migrated |
| `sendMessage(bot, message, history)` | `POST {bot.endpointUrl}` | `{message, history: ChatMessage[]}` | `ChatReply` `{content, citations?: {document,page}[], latencyMs}` |
| `classifyDocument(bot, input)` | `POST {bot.endpointUrl}` | `{text?, fileName?}` (file upload in real API) | `ClassifierPrediction` `{label, confidence, top3:[{label,score}], latencyMs}` |
| `getThresholds(botType)` | `GET /thresholds/{botType}` | `BotType` | `CheckDefinition[]` |
| `getTestSets(botType?)` | `GET /test-sets?botType=` | `BotType?` | `TestSetSummary[]` `{id,name,botType,version,status,checksum,caseCount,reviewedCount,updatedAt}` |
| `getPublishedTestSets(botType)` | `GET /test-sets?botType=&status=published` | `BotType` | `TestSetSummary[]` |
| `getTestSet(id)` | `GET /test-sets/{id}` | id | `TestSet` (summary + `cases: TestCase[]`) |
| `createTestSet({name, botType})` | `POST /test-sets` | `{name, botType}` | `TestSet` (Draft v1) |
| `createNewVersion(id)` | `POST /test-sets/{id}/versions` | id (must be Published) | `TestSet` (Draft v+1, same bot type) |
| `updateTestCase(testSetId, testCase)` | `PUT /test-sets/{id}/cases/{caseId}` | `TestCase` (Draft only) | `TestCase` |
| `addTestCase(testSetId, testCase)` | `POST /test-sets/{id}/cases` | `TestCase` (Draft only) | `TestCase` |
| `markCaseReviewed(testSetId, caseId)` | `POST /test-sets/{id}/cases/{caseId}/review` | ids | `TestCase` |
| `publishTestSet(id)` | `POST /test-sets/{id}/publish` | id | `TestSet`; **error if any case is unreviewed** |
| `runTest(config, onProgress?)` | `POST /runs` (+ SSE/polling for progress) | `{botType, botId, testSetId}` | `Run`; **error unless set is Published and bot type matches** |
| `getRuns()` | `GET /runs` | – | `RunSummary[]` |
| `getRun(runId)` | `GET /runs/{id}` | id | `Run` |
| `getReports(filter?)` | `GET /reports?search=&botType=&result=` | `ReportFilter` | `Report[]` `{id,name,botType,botName,result:'pass'\|'fail',runId,createdAt}` |
| `getReportData(reportId)` | `GET /reports/{id}/data` | id | `Run` (the Excel file is built in the browser from this) |

Key shapes:

- `TestCase` = `RagTestCase | ConversationalTestCase | ClassifierTestCase`, discriminated by `botType`.
- `Verdict` = `'pass' | 'fail' | 'not_applicable' | 'error'`.
- `Run` carries `outcome`, `exitCode`, per-check `CheckResult[]`, `latency {p50, p95}`, `totals`, `caseResults[]` (each check has `verdict`, `reason`, `evidence`), plus `confusionMatrix` and `classMetrics` for classifiers.
- Run/report names follow `botType_BotName_YYYYMMDD_HHMMSS`.

## Audit rules and where they are enforced

| Rule | UI | Service / lib |
|---|---|---|
| Test set bot type is fixed | Shown read-only as a tag; chosen once in "New test set" | `updateTestCase`/`addTestCase` reject a mismatched type |
| Published sets are locked | Lock icon, banner, no editors, only "Create new version" | `assertEditable()` in `testSetService` |
| Publish blocked until all reviewed | Disabled button + tooltip + visible text ("2 cases still need review") | `publishTestSet` throws |
| Run only published sets of the bot's type | Dropdown lists only those; empty state links to Test Sets | `runTest` validates |
| NOT APPLICABLE is never 0 | Grey badge with reason; scores shown as "N/A"; excluded from rates | `passRate()` excludes N/A; `formatScore(null)` → "N/A" |
| ERROR counts as FAIL | Amber badge says "(counts as FAIL)"; totals line spells it out | `totalFailures()`, `passRate()` |
| p50 / p95 only | Latency card shows exactly those two | `percentile()`; no average helper exists |
| Two clicks to a cause | "Show N failing" (or toggle) → "View evidence" opens the drawer | – |

## Notes

- Checksums are fake 64-hex strings (`services/mock/fakeHash.ts`). Do not treat them as real SHA-256.
- `xlsx` 0.18.5 is the last version on npm; SheetJS now publishes newer builds from its own CDN. Consider that when productionising.
- Mock bots whose id is in `WEAK_BOT_IDS` (`services/mock/store.ts`) always produce NOT CERTIFIED runs, so both outcomes can be demoed.


## Test Arena is real (RAG)

Test sets, cases, runs and reports now come from the database through two backends:
`VITE_API_BASE_URL` (UI API: data) and `VITE_ENGINE_BASE_URL` (Engine: starts runs, generates test cases from a PDF).
Both are baked in at build time: set them on Vercel and redeploy. Only RAG bots can be run for now; the other bot types
can have test sets and show "coming soon" for runs. The Playground chat replies are still mocked.

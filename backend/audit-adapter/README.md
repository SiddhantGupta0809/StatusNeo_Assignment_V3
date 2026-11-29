# Audit Adapter

A **connector** that lets ANY RAG chatbot, whatever its own request and response format, appear to the AI Audit App as a bot that speaks the audit contract. Per target bot, only a small
`config.yaml` (and, rarely, a small `hook.py`) changes. The audit app and the target bot are not modified: you add one row to the audit app's `bots` table pointing at the adapter.

```
Audit app --POST /rag/<slug>/ask (audit contract)--> ADAPTER --(the bot's own request)--> target RAG bot (Dify, in-house, ...)
          <-- {content, refused, citations, retrieved, context, latencyMs} --          <--(the bot's own reply)--
```

```
audit-adapter/engine/
  app/            FastAPI app: /health, POST /rag/{slug}/ask, GET /rag/{slug}/info, CORS, rate limit
  core/           the translation engine (pure functions where possible): paths, templating, config, mapper, client, hooks, run, describe
  adapters/       ONE FOLDER PER LIVE TARGET: <slug>/config.yaml (+ optional hook.py)   (empty until you add one)
    _examples/    dify_chatbot, generic_json, with_chunks, chat_completions_style, hook_example (copy one; they are NOT live)
  templates/adapter/   a blank, fully annotated config.yaml and a hook.py skeleton
  scripts/        try_upstream.py (debug a mapping), check_contract.py (verify an adapter the way the audit app calls it)
  tests/          pytest, no network, no secrets: 177 tests, fake targets via httpx.MockTransport
```

## Add a target bot in 6 steps

1. `cp -r engine/templates/adapter engine/adapters/<slug>` (or copy an `_examples` folder). The folder name MUST equal `slug` (lowercase letters, digits, underscores). Delete `hook.py` unless you need it.
2. Edit `config.yaml` from the target's real request and reply (one redacted example of each is enough). Secrets are `{{env.NAME}}` references, never values.
3. Put the secrets in `engine/.env` (local) and later in Railway variables. Never in git or chat.
4. See the request without sending anything: `python -m scripts.try_upstream <slug> "a question" --fake-env`. Then call the target: `python -m scripts.try_upstream <slug> "a question" --send`
   (it calls the target ONCE and prints the raw reply and the audit reply mapped from that same reply, with secrets masked). Repeat until the mapping is right.
5. Run the service (`uvicorn app.main:app --port 8003`) and verify it exactly as the audit app calls it:
   `python -m scripts.check_contract http://localhost:8003 <slug> --question "A question the bot answers?" --origin <audit frontend origin>`. Every line must PASS. Read `GET /rag/<slug>/info` and the notes it prints.
6. Commit and push (including `engine/adapters/<slug>/`: an uncommitted folder is not deployed), deploy, and register the bot in the audit app:
   `insert into public.bots (bot_type_id, bot_name, description, bot_url) select t.bot_type_id, '<Name>_Rag_bot', '<one line>', 'https://<adapter-url>/rag/<slug>/ask' from public.bot_types t where t.code = 'rag' on conflict (bot_name) do nothing;`

## The audit contract the adapter serves

`POST /rag/<slug>/ask`, JSON, camelCase. Request `{message: 1..2000 chars, history: [{role: user|assistant, content: <=4000}] (<=20), includeContext: bool}`.
Reply `{content, citations: [{document, page, policyId, section, chunkId, score}], latencyMs, refused, queryId (always null), retrieved?: [{chunkId, page, pageEnd, similarity, sectionPath, text}], context?: [{n, chunkId, document, page, policyId, section, text}]}`.
`retrieved`/`context` appear only when `includeContext` is true AND the target exposes them. Errors are JSON `{"detail": "..."}`: 404 unknown adapter, 422 invalid input, 429 rate limit, 502 target failure, 500 unexpected. `GET /health`, `GET /rag/<slug>/info`. CORS from `ALLOWED_ORIGINS`.

**Evidence is never invented.** If the target does not give something, the adapter omits it (`null`), or returns an empty `citations` list. An EMPTY list means "retrieval ran and found nothing"; an ABSENT one means "not exposed". A refusal carries no citations. A value that cannot be read as the
contract type (a page "p. 4", a score "high") is a 502 with a clear message, never a guess. A missing `chunkId` becomes the passage's rank in that reply (a per-reply handle, not a database id).

## Which audit checks work, by what the target exposes

How the AI Audit App scores a bot (read from its code; the first three rows were also observed in the runs below, the last row is from the code only):

| The target returns | Retrieval metrics (precision, recall, MRR) | `retrieval_recall` | `citation_accuracy` | `faithfulness` |
|---|---|---|---|---|
| answer + citations + **chunk text** + pages (full evidence) | computed | computed | by page, or by the same text | judged against the context text |
| answer + chunk text, **no pages** (Dify-style) | computed | computed | through the context text only | judged against the context text |
| answer + **citations with pages only** (no chunks) | NOT APPLICABLE | **FAILS** (no chunk text to compare) | by page | judged without context text |
| answer only | NOT APPLICABLE | **FAILS** | **FAILS** ("the bot returned no citations") | judged without context text |

`refusal_correctness` reads the `refused` flag: with no refusal rule `refused` is always false, so refusal checks are unreliable. `GET /rag/<slug>/info` states all of this for the mapping you wrote, and `check_contract` prints it as notes.

**Real runs** (this repository, scratch Postgres, the audit app's own Engine and UI API, one `bots` row per target, a 4-case RAG test set: 3 answerable, 1 out of scope; three fake targets over real HTTP):

| Target (fake) | Outcome | Pass / fail / N/A | What happened |
|---|---|---|---|
| full evidence (`with_chunks`) | CERTIFIED | 32 / 0 / 8 | all 10 RAG checks computed |
| citations with pages only (`generic_json`) | NOT CERTIFIED | 20 / 3 / 17 | `retrieval_recall` failed on all 3 answerable cases; context precision, recall and MRR NOT APPLICABLE; the other checks passed |
| Dify-style, ~105-character passages, no pages (`dify_chatbot`) | CERTIFIED | 32 / 0 / 8 | all computed; `context_recall` 0.897 (the fragments cover most, not all, of each expected passage); `citation_accuracy` passed through the context text |

Caveats, stated plainly: the judged checks (faithfulness, relevance, correctness) used the audit app's stand-in judge (no LangSmith/OpenAI key), and the targets and their tiny corpus are fakes, so these runs prove the wiring and the evidence rules, not any real bot's quality.
That a bot can be NOT CERTIFIED only because it exposes less evidence is a property of the audit app (see Limits).

## Mapping reference (`config.yaml`)

Unknown keys are rejected (a typo fails the deploy). Everything below is optional unless marked required.

| Key | Meaning |
|---|---|
| `slug` (required), `display_name` (required) | the folder name and the label shown by `/info` |
| `upstream.url` (required), `method` (`POST` or `GET`) | the target's endpoint; GET sends `query`, never a body |
| `upstream.auth: {header, value}` | one header, normally `Bearer {{env.NAME}}`; `upstream.headers` for more |
| `upstream.query`, `upstream.body` | request parameters and body; templates (below) |
| `upstream.timeout_s` | at most 55 (the audit app waits 60 s); the retries stay inside it |
| `upstream.retry: {statuses, attempts, backoff_s}` | for example `[429, 503]`, 3 attempts, 1 s doubling |
| `upstream.error_code_path` | a path to a short CODE in the target's error reply; only the code appears in the 502 message |
| `history: {max_turns, role_map, role_key, content_key, user_label, assistant_label}` | how the audit's history is translated; used only if `upstream` mentions `{{history}}`, `{{history_text}}` or `{{messages}}` |
| `session: {create: <upstream-like block>, id_path}` | a call made before every question; its reply's id becomes `{{session_id}}` |
| `response.content` (required) | a path, or a list of fallback paths |
| `response.refusal` | a list of rules combined with OR (below) |
| `response.evidence_list` | the target's list of passages; `citations`, `retrieved`, `context` read it unless they set `from:` |
| `response.citations / retrieved / context` | `{from?, fields: {...}}`; allowed fields: citations `document` (required), `page`, `policyId`, `section`, `chunkId`, `score`; retrieved `text` (required), `chunkId`, `page`, `pageEnd`, `similarity`, `sectionPath`; context `document` + `text` (required), `chunkId`, `page`, `policyId`, `section` |
| a field value | a path, `$index` (the passage's rank), `{path: [...], default: x}` or `{const: x}` |
| `response.page_from_text: {regex, text_path}` | OPT-IN HEURISTIC: group 1 of the first match in the passage text becomes the page when the target gives none. Unreliable by nature; off by default |

**Paths** read the target's reply: `answer`, `data.text`, `choices[0].message.content`, `items[-1]`, `sources[*].title` (every element where the rest exists), `["odd.key"]`. A path that does not exist is "missing"; a null is a value. No `eval`, no JSONPath library.
**Templates** (`upstream`, `session`): `{{message}}`, `{{history}}` (a list of `{role, content}`), `{{history_text}}` ("User: ...\nAssistant: ..."), `{{messages}}` (history + the question as a last user message), `{{session_id}}`, `{{env.NAME}}`. A value that is exactly one variable keeps its type
(a list stays a list); inside longer text it is inserted as text. An unknown variable or an unset environment variable fails the deploy; a secret's value is never printed.
**Refusal rules** (OR): `starts_with: [phrases]` (case, spaces and curly quotes ignored; only an OPENING counts), `matches: <regex>`, `{path, equals}` or `{path, truthy}`, `{empty: <path>}` (a missing or empty list), `{min_best_score: x}` (the best passage score is below x).
**History modes** are just templates: leave `{{history}}` out to ignore it (single-turn or server-side memory); use `{{history}}`, `{{history_text}}` or `{{messages}}` to send it; `max_turns` and `role_map` adapt it. Stateful targets: a `session:` block, or a hook.

## Hooks (the escape hatch)

If a target does not fit the declarative mapping, add `engine/adapters/<slug>/hook.py` with either or both of `build_request(message, history, ctx) -> dict | None` (`{method, url, headers, params, json}`; None = use the config's request) and
`parse_response(body, ctx) -> dict | None` (`{content, refused, citations, retrieved, context}`; None = use the config's mapping). `ctx.env` is a read-only mapping of environment variables, `ctx.slug` the name. What a hook returns is validated exactly like the declarative mapping.
Hooks load only from the adapter's own folder (a symlink to outside is refused), run only repository code, and a hook that raises becomes a 502 naming only the exception type. See `adapters/_examples/hook_example`.

## Example: Dify Cloud (the first real target)

`adapters/_examples/dify_chatbot` is built from Dify's "Send Chat Message" API reference and two REAL replies (kept as test fixtures). To use it: copy it to `adapters/dify_ecommerce/` (set `slug` to match), set `DIFY_BASE_URL` (`https://api.dify.ai/v1`) and `DIFY_API_KEY` (the APP key, `app-...`) in the environment.
In Dify: the app must be a published **Chatbot** (Agent apps stream only), with **Citations and Attributions** on (otherwise Dify sends no passages), and its instructions must make a refusal start with the phrase in `response.refusal` (the example uses "I'm sorry, but I don't have that information").

- The request is `{query, inputs: {}, user: "audit-app", response_mode: "blocking", conversation_id: ""}`: a new conversation per question. Dify keeps its own memory, so the audit's history is ignored (exact for Test Arena runs; Playground follow-ups lose context).
- `chunkId` is Dify's `position` (its `segment_id` is a UUID); the passage text is passed through exactly as Dify sends it; `page` is mapped but is null in the replies seen so far.
- Dify lists passages even for an off-topic question (best scores 0.32 and 0.35 across the off-topic replies seen, against 0.78 for an answerable one), so refusal is detected by the PHRASE, not by an empty list. **Dify words its refusals differently from one call to the next**
  (real replies: "I'm sorry, but I don't have that information.", "...I don't have information on chocolate cake recipes.", "...I can't provide a recipe for chocolate cake."), so the example matches the opening "I'm sorry, but I don't / can't / cannot / am unable". The robust fix is in the Dify app:
  tell it to answer with ONE fixed sentence when the context has no answer. An optional `min_best_score` rule ships commented out: a few samples are not evidence for a number.
- Dify does not say which passages the answer used, so on an answer every attached passage is listed as a citation; on a refusal citations are empty.
- **Finding from the real replies:** the passages are about 100 characters (some are sentence tails such as "email."). That is the Dify KNOWLEDGE BASE'S chunk size, not truncation by the API. Expected passages in a test set are longer, so the text-overlap checks (`retrieval_recall`, context recall) and the context the judge sees will under-score
  that bot: a real property of the Dify setup. Re-index it with a larger maximum chunk length (or Parent-child mode), run the audit again and compare.
- Dify answers 429 when too many requests hit an app at once (the audit runs 4 in parallel): the example retries 429/503 with a doubling pause. The free Sandbox has limited credits, so keep test sets small to start; do not trust any quota figure that is not on your own Dify plan page.

## Security posture (read this)

The adapter's endpoint is **unauthenticated** because the audit app cannot send an API key, and it holds the target's credentials. Mitigations built in: a per-client-address rate limit (`RATE_LIMIT_PER_MINUTE`, default 120, in memory, one process), the audit contract's input limits, no request or reply content in logs
(only adapter, status, latency), no secrets in configs, error messages, `/info` or debug output, the `ALLOWED_ORIGINS` CORS allow-list, redirects not followed, hooks restricted to the repository. What you should do: use an unguessable slug, give the target a key with the least privilege and a spend limit,
and do not point the adapter at a target whose key could do more than answer questions. A shared-secret header would need the audit app to send it (a follow-up).

## Deploy on Railway

A new service whose **root directory** is `engine/` (in this repository: `backend/audit-adapter/engine`); the start command and health check come from `engine/railway.json`. Variables: `ALLOWED_ORIGINS` (the audit frontend's Vercel origin, exact, no trailing slash), optionally `RATE_LIMIT_PER_MINUTE`, and the
secret variables your adapters reference (for Dify: `DIFY_BASE_URL`, `DIFY_API_KEY`). A missing variable fails the deploy with its name. Commit and push `engine/adapters/<slug>/` first. Then `GET /health` must list the slug, and `check_contract` against the Railway URL must pass before you insert the `bots` row.

## Limits

No authentication (above), no streaming (a hook may collect a stream; Dify Agent apps stream only), no database, no automatic discovery of a target's schema, no history replay for stateful targets (use a `session:` block or a hook). Latency includes the target call and any retries. One process: the rate limit is per process.
The audit app scores what it is given: a bot that exposes less evidence can fail `retrieval_recall` or `citation_accuracy` only because of that (see the table). Treating missing evidence as NOT APPLICABLE is a decision for the audit app, not this adapter.

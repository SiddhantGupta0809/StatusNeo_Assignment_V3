# AI_LOG: Audit Adapter

## 1. Initial build (29 Nov 2026)
Built from `V3/Prompts/12_Audit_Adapter.txt` (location: `V3/backend/audit-adapter/`, as the reviewer asked, instead of a sibling folder).

- **Engine:** `core/paths.py` (a safe path language), `templating.py` (JSON-aware request templates, `{{env.NAME}}`), `config.py` (strict models; paths, templates, regexes and environment variables checked at load), `mapper.py` (request building, reply normalisation, refusal rules, evidence rules),
  `client.py` (timeout, retry with doubling backoff inside the budget, safe errors), `hooks.py` (optional `hook.py`), `run.py`, `describe.py` (what a mapping means for the audit's checks, served by `/info`).
- **Service:** `POST /rag/{slug}/ask`, `GET /rag/{slug}/info`, `GET /health`, CORS, in-memory per-client rate limit, clean JSON errors, logs with status and latency only.
- **Examples:** `dify_chatbot` (the first real target, from the Dify API reference and two real replies saved as fixtures), `generic_json` (citations only), `with_chunks` (full evidence), `chat_completions_style` (OpenAI-style, history as messages), `hook_example` (signed request, reshaped reply); a blank annotated template.
- **Tools:** `scripts/try_upstream.py` (dry run / `--send`, secrets masked, `--fake-env`), `scripts/check_contract.py` (adapted from the rag-service: a target may legitimately expose no chunks or scores, reported as a NOTE).
- **Verified:** 177 tests; all 3 tested adapters pass `check_contract` 11/11 over real HTTP against fake targets; then the audit app's own Engine and UI API on a scratch database, three `bots` rows, one test set, three real runs (table in the README: full evidence CERTIFIED 32/0/8; citations-only NOT CERTIFIED 20/3/17 because
  `retrieval_recall` fails and the retrieval metrics are N/A; Dify-style fragments CERTIFIED 32/0/8 with `context_recall` 0.897). Judged checks used the audit app's stand-in judge; the targets are fakes. No real third-party chatbot was called.

### Deviations from the prompt
- The project lives in `V3/backend/audit-adapter/` (reviewer's request), not a sibling folder.
- Declarative `session:` is implemented (a pre-call whose reply gives `{{session_id}}`); history modes are expressed through templates (`{{history}}`, `{{history_text}}`, `{{messages}}`, `max_turns`, `role_map`) rather than a separate mode switch.
- Added `$index`, `const` and `default` field sources, a `matches` rule, and a `chunkId` default (the passage's rank) so targets without ids work.
- Knowledge-API "enrichment" for Dify was dropped (the reviewer declined a Knowledge API key, and it would return the same small chunk).
- The two real Dify replies show passages of about 100 characters: the cause is the Dify knowledge base's chunking, not API truncation (an earlier note in the spec said truncation; it was corrected).

## 2. First live check against the real Dify app (29 Nov 2026)
- The reviewer ran `try_upstream dify_ecommerce "..." --send` with the real app. **Two findings:** (1) `--send` called the target TWICE (once for the raw reply, once for the mapping), so the raw and mapped replies differed ("I don't have information on..." vs "I can't provide a recipe..."): fixed, it now calls once and
  maps the reply it shows (test added); (2) **Dify words its refusals differently on every call**, so the single-phrase rule missed one of three real wordings (`refused: false` for an off-topic question). The rule now matches the opening "I'm sorry, but I don't / can't / cannot / am unable" (example and the reviewer's `dify_ecommerce` copy);
  the third real reply is a fixture; tests cover all three wordings, curly apostrophes and ordinary answers that must NOT count as refusals (188 tests). The robust fix remains in the Dify app (one fixed refusal sentence).

## 3. Contract check against the real adapter (29 Nov 2026)
- `check_contract` against the LOCAL adapter fronting the real Dify app: 10 of 11 PASS (health, info, answer, includeContext shape, off-topic refusal, history, the three 422 checks, 404). The CORS line failed because the local server was started without the Vercel origin in `ALLOWED_ORIGINS`: restart it with
  `ALLOWED_ORIGINS=https://<vercel origin>,http://localhost:5173` and re-run (expect 11/11). On Railway the variable is a service setting.
- A user error worth noting: "connection refused" on all 11 lines meant the server was not running (it must stay up in its own terminal, with the Dify variables exported there).

## Open items
1. First live check against the real Dify app (human step, key in their own shell): `try_upstream dify_ecommerce "..." --send`, then `check_contract`; deploy; insert the `bots` row (README, step 6).
2. Follow-ups for the audit app (a decision, not this project): treat missing evidence as NOT APPLICABLE for `retrieval_recall` and for citation accuracy without pages; an optional shared-secret header on bot calls; a UI to try a mapping.

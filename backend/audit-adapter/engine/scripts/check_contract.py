"""Check a RUNNING engine against the contract the AI Audit App relies on, exactly as the audit calls it.

  python -m scripts.check_contract https://<engine-host> <slug> --question "An answerable question?" [--origin https://<audit-frontend>]

Prints PASS / FAIL for every check and exits 1 if any failed. Run it after deploying and before inserting the bots row in the audit app.
(Copied from the rag-service and adapted: an adapter's target may legitimately expose no retrieved chunks or no scores. That is reported as a NOTE, not a
failure, because the adapter must never invent evidence; GET /rag/<slug>/info says which audit checks that affects.)
"""
from __future__ import annotations

import argparse
import sys
from typing import Any, Callable

NOT_IN_DOCUMENT = "What is the best recipe for chocolate cake?"  # an unrelated question: the bot must refuse it
Result = tuple[str, bool, str]


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _problems_with_answer(body: dict, *, include_context: bool, refused: bool) -> list[str]:
    bad: list[str] = []
    if not isinstance(body.get("content"), str) or not body["content"].strip():
        bad.append("content must be a non-empty string")
    if not isinstance(body.get("refused"), bool):
        bad.append("refused must be a boolean")
    elif body["refused"] != refused:
        bad.append(f"refused should be {refused}")
    if not _is_int(body.get("latencyMs")):
        bad.append("latencyMs must be an integer")
    if body.get("queryId") is not None and not isinstance(body["queryId"], str):
        bad.append("queryId must be a string or null")
    citations = body.get("citations")
    if not isinstance(citations, list):
        bad.append("citations must be a list")
        citations = []
    if refused and citations:
        bad.append("a refusal must have no citations")
    if not refused and not citations:
        bad.append("note: the answer carries no citations (the target gives none, or the mapping has none)")
    for i, c in enumerate(citations):
        if not isinstance(c.get("document"), str) or not c["document"]:
            bad.append(f"citations[{i}].document must be a non-empty string")
        if c.get("page") is not None and not _is_int(c["page"]):
            bad.append(f"citations[{i}].page must be an integer or null")
        if not _is_int(c.get("chunkId")):
            bad.append(f"citations[{i}].chunkId must be an integer")
        if c.get("score") is not None and not _is_num(c.get("score")):
            bad.append(f"citations[{i}].score must be a number or null")
    if not include_context:
        if body.get("retrieved") is not None or body.get("context") is not None:
            bad.append("retrieved and context must be absent (null) unless includeContext is true")
        return bad
    retrieved, context = body.get("retrieved"), body.get("context")
    if retrieved is None and context is None:
        return bad + ["note: the target exposes neither retrieved chunks nor context: retrieval checks cannot be scored (see /info)"]
    if retrieved is not None and not isinstance(retrieved, list) or context is not None and not isinstance(context, list):
        return bad + ["retrieved and context must be lists (or absent) when includeContext is true"]
    retrieved, context = retrieved or [], context or []
    for i, r in enumerate(retrieved):
        if not _is_int(r.get("chunkId")) or not (r.get("similarity") is None or _is_num(r.get("similarity"))) or not isinstance(r.get("text"), str) or not r["text"]:
            bad.append(f"retrieved[{i}] needs chunkId (int), similarity (number or null) and non-empty text")
        for key in ("page", "pageEnd"):
            if r.get(key) is not None and not _is_int(r[key]):
                bad.append(f"retrieved[{i}].{key} must be an integer or null")
        if "sectionPath" not in r:
            bad.append(f"retrieved[{i}].sectionPath is missing")

    for i, blk in enumerate(context):
        if blk.get("n") != i + 1:
            bad.append(f"context[{i}].n must be {i + 1} (numbered from 1 in order)")
        if not isinstance(blk.get("text"), str) or not blk["text"] or not isinstance(blk.get("document"), str):
            bad.append(f"context[{i}] needs text and document")
    known = {blk.get("chunkId") for blk in context}
    for i, c in enumerate(citations if context else []):
        if c.get("chunkId") not in known:
            bad.append(f"citations[{i}].chunkId {c.get('chunkId')} is not in context (a citation must point at a block the model saw)")
    return bad


def run_checks(http: Any, slug: str, question: str, off_topic: str = NOT_IN_DOCUMENT, origin: str | None = None) -> list[Result]:  # noqa: C901
    """`http` is anything with get/post/options returning an object with status_code, json(), headers (httpx.Client or a Starlette TestClient)."""
    results: list[Result] = []
    url = f"/rag/{slug}/ask"

    def check(name: str, fn: Callable[[], list[str]]) -> None:
        try:
            problems = fn()
        except Exception as exc:  # noqa: BLE001 - a connection error is a failed check, not a crash
            problems = [f"{type(exc).__name__}: {str(exc)[:200]}"]
        failures = [p for p in problems if not p.startswith("note:")]
        results.append((name, not failures, "; ".join(problems)))

    def health() -> list[str]:
        r = http.get("/health")
        body = r.json()
        return [] if r.status_code == 200 and body.get("status") == "ok" and slug in body.get("adapters", []) else [f"HTTP {r.status_code} {body}"]

    def info() -> list[str]:
        r = http.get(f"/rag/{slug}/info")
        b = r.json() if r.status_code == 200 else {}
        if r.status_code != 200 or not b.get("displayName") or "mapping" not in b or "auditChecks" not in b:
            return [f"HTTP {r.status_code}"]
        return [f"note: {check} -> {effect}" for check, effect in b["auditChecks"].items() if effect.isupper() or effect.startswith(("NOT APPLICABLE", "FAILS", "UNRELIABLE", "judged WITHOUT"))]

    def answer(include: bool) -> Callable[[], list[str]]:
        def run() -> list[str]:
            r = http.post(url, json={"message": question, "history": [], "includeContext": include})
            if r.status_code != 200:
                return [f"HTTP {r.status_code} {r.text[:150]}"]
            return _problems_with_answer(r.json(), include_context=include, refused=False)
        return run

    def refusal() -> list[str]:
        r = http.post(url, json={"message": off_topic, "history": [], "includeContext": True})
        if r.status_code != 200:
            return [f"HTTP {r.status_code} {r.text[:150]}"]
        return _problems_with_answer(r.json(), include_context=True, refused=True)

    def history() -> list[str]:
        turns = [{"role": "user", "content": question}, {"role": "assistant", "content": "An answer."}]
        r = http.post(url, json={"message": "And can you say more about that?", "history": turns, "includeContext": True})
        return [] if r.status_code == 200 and isinstance(r.json().get("content"), str) else [f"HTTP {r.status_code}"]

    def rejects(payload: dict, what: str) -> Callable[[], list[str]]:
        def run() -> list[str]:
            r = http.post(url, json=payload)
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            return [] if r.status_code == 422 and isinstance(body.get("detail"), str) else [f"{what}: expected 422 with a detail message, got HTTP {r.status_code}"]
        return run

    def unknown() -> list[str]:
        r = http.post("/rag/no_such_bot_here/ask", json={"message": "hi"})
        return [] if r.status_code == 404 and isinstance(r.json().get("detail"), str) else [f"expected 404 JSON, got HTTP {r.status_code}"]

    check("GET /health is ok and lists the adapter", health)
    check(f"GET /rag/{slug}/info (mapping summary and what it means for the audit checks)", info)
    check("POST /ask answers (includeContext false: no retrieved/context)", answer(False))
    check("POST /ask with includeContext: retrieved[] / context[] well-formed when the target exposes them", answer(True))
    check("POST /ask refuses an off-topic question (refused true, no citations)", refusal)
    check("POST /ask accepts a conversation history", history)
    check("422 for an empty message", rejects({"message": ""}, "empty message"))
    check("422 for a message over 2,000 characters", rejects({"message": "x" * 2001}, "long message"))
    check("422 for more than 20 history turns", rejects({"message": "hi", "history": [{"role": "user", "content": "q"}] * 21}, "long history"))
    check("404 JSON for an unknown bot", unknown)
    if origin:
        def cors() -> list[str]:
            ok = http.options(url, headers={"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
            bad = http.options(url, headers={"Origin": "https://not-allowed.example", "Access-Control-Request-Method": "POST"})
            problems = []
            if ok.headers.get("access-control-allow-origin") != origin:
                problems.append(f"{origin} is not allowed: add it to ALLOWED_ORIGINS")
            if "access-control-allow-origin" in bad.headers:
                problems.append("an unlisted origin is allowed")
            return problems
        check(f"CORS preflight allows {origin} (and nothing else)", cors)
    return results


def main(argv: list[str] | None = None) -> int:
    import httpx

    p = argparse.ArgumentParser(prog="python -m scripts.check_contract", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("base_url")
    p.add_argument("slug")
    p.add_argument("--question", required=True, help="a question the document answers")
    p.add_argument("--off-topic", default=NOT_IN_DOCUMENT, help="a question the document does NOT answer (the bot must refuse it)")
    p.add_argument("--origin", help="the audit app's frontend origin, to check the CORS preflight")
    args = p.parse_args(argv)
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=60) as client:
        results = run_checks(client, args.slug, args.question, args.off_topic, args.origin)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"\n{len(results) - failed}/{len(results)} checks passed" + ("" if not failed else f", {failed} FAILED: do not register this bot yet"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

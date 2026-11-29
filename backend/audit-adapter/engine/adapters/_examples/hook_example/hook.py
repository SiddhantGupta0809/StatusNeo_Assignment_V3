"""Example hook. Only the two functions below are called. Keep hooks small, pure and free of secrets (read them from ctx.env).

build_request(message, history, ctx) -> dict | None
    Return {"method", "url", "headers", "params", "json"} to REPLACE the declarative request, or None to use it.
parse_response(body, ctx) -> dict | None
    Return {"content", "refused", "citations", "retrieved", "context"} (the audit shapes; see the README), or None to use the declarative mapping.
    What you return is validated exactly like the declarative mapping. Never invent citations or passages the target did not give.
"""
import hashlib


def build_request(message, history, ctx):
    secret = ctx.env["HOOK_BOT_SECRET"]
    signature = hashlib.sha256((secret + message).encode()).hexdigest()
    return {"method": "POST", "url": ctx.env["HOOK_BOT_URL"] + "/ask", "headers": {"X-Signature": signature}, "json": {"q": message}}


def parse_response(body, ctx):
    answer, _, refs = body["result"].partition(" ||| ")
    citations = []
    for ref in filter(None, refs.split(";")):
        document, _, page = ref.partition("#p")
        citations.append({"document": document, "page": int(page) if page.isdigit() else None})
    return {"content": answer, "refused": answer.lower().startswith("i do not know"), "citations": citations}

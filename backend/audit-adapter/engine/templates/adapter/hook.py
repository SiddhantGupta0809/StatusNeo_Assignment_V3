"""Optional. Delete this file unless the declarative mapping in config.yaml cannot express your target.

build_request(message, history, ctx) -> dict | None   {"method", "url", "headers", "params", "json"}; None = use config.yaml's request
parse_response(body, ctx) -> dict | None              {"content", "refused", "citations", "retrieved", "context"}; None = use config.yaml's mapping
ctx.env is a read-only mapping of environment variables (secrets live there); ctx.slug is the adapter's name.
Whatever you return is validated like the declarative mapping. Never invent citations or passages the target did not give.
"""


def parse_response(body, ctx):
    return None

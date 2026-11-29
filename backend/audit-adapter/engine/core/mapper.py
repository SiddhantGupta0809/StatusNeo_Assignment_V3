"""Turns (message, history) into the target's request, and the target's reply into the audit contract. Pure functions; no network.

Evidence rules (the audit reads these, so they are fixed): never fabricate. `retrieved`/`context` are omitted (null) when the target does not expose
them; an EMPTY list means "retrieval ran and found nothing". A refusal carries no citations. A value that cannot be read as the contract type is an
error (a 502 with a clear message), never a guess.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from core import paths, templating
from core.config import AdapterConfig, FieldSpec, ItemMap, RefusalRule
from core.paths import MISSING


class MappingError(ValueError):
    """The target's reply cannot be turned into an audit reply (the message says what and where; it never contains secrets)."""


@dataclass
class UpstreamRequest:
    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    json: Any = None
    used_env: set[str] = field(default_factory=set)


# ------------------------------------------------------------------------------------------------ request
def history_values(cfg: AdapterConfig, history: list[dict], message: str) -> dict[str, Any]:
    """{{history}}, {{history_text}}, {{messages}} (history + the new message) for the request template."""
    h = cfg.history
    kept = history[-h.max_turns:] if h.max_turns else []
    mapped = [{h.role_key: h.role_map.get(t["role"], t["role"]), h.content_key: t["content"]} for t in kept]
    text = "\n".join(f"{h.user_label if t['role'] == 'user' else h.assistant_label}: {t['content']}" for t in kept)
    new = {h.role_key: h.role_map.get("user", "user"), h.content_key: message}
    return {"history": mapped, "history_text": text, "messages": [*mapped, new]}


def _render_upstream(up, values: Mapping[str, Any], env: Mapping[str, str], used: set[str]) -> UpstreamRequest:
    headers = {str(k): str(v) for k, v in templating.render(up.headers, values, env, used).items()}
    if up.auth:
        headers[templating.render(up.auth.header, values, env, used)] = templating.render(up.auth.value, values, env, used)
    return UpstreamRequest(
        method=up.method, url=templating.render(up.url, values, env, used), headers=headers,
        params=templating.render(up.query, values, env, used),
        json=None if up.body is None else templating.render(up.body, values, env, used), used_env=used)


def build_request(cfg: AdapterConfig, message: str, history: list[dict], env: Mapping[str, str], session_id: str | None = None) -> UpstreamRequest:
    values: dict[str, Any] = {"message": message, **history_values(cfg, history, message)}
    if session_id is not None:
        values["session_id"] = session_id
    return _render_upstream(cfg.upstream, values, env, set())


def build_session_request(cfg: AdapterConfig, env: Mapping[str, str]) -> UpstreamRequest:
    assert cfg.session is not None
    return _render_upstream(cfg.session.create, {}, env, set())


def session_id_from(cfg: AdapterConfig, body: Any) -> str:
    assert cfg.session is not None
    value = paths.get(body, cfg.session.id_path)
    if value is MISSING or value in (None, "") or isinstance(value, (dict, list, bool)):
        raise MappingError(f"the session reply has no id at '{cfg.session.id_path}'")
    return str(value)


# ------------------------------------------------------------------------------------------------ response
def _int(value: Any, what: str) -> int:
    if isinstance(value, bool):
        raise MappingError(f"{what} must be a whole number, got a boolean")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"\s*-?\d+\s*", value):
        return int(value)
    raise MappingError(f"{what} must be a whole number, got {type(value).__name__}")


def _float(value: Any, what: str) -> float:
    if isinstance(value, bool):
        raise MappingError(f"{what} must be a number, got a boolean")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            pass
    raise MappingError(f"{what} must be a number, got {type(value).__name__}")


def _text(value: Any, what: str) -> str:
    if not isinstance(value, str):
        raise MappingError(f"{what} must be text, got {type(value).__name__}")
    return value


COERCE = {"chunkId": _int, "page": _int, "pageEnd": _int, "score": _float, "similarity": _float,
          "document": _text, "policyId": _text, "section": _text, "sectionPath": _text, "text": _text}


def _read_field(spec: str | FieldSpec, element: Any, index: int) -> Any:
    if spec == "$index":
        return index
    if isinstance(spec, str):
        return paths.get(element, spec)
    if spec.path is None:
        return spec.const
    value = paths.first_of(element, spec.path)
    return spec.default if value is MISSING else value


def _map_item(kind: str, item: ItemMap, element: Any, index: int, cfg: AdapterConfig) -> dict[str, Any]:
    out: dict[str, Any] = {}
    where = f"{kind}[{index - 1}]"
    for name, spec in item.fields.items():
        raw = _read_field(spec, element, index)
        out[name] = None if raw is MISSING or raw is None else COERCE[name](raw, f"{where}.{name}")
    pft = cfg.response.page_from_text
    if pft and "page" in item.fields and out.get("page") is None:
        text = paths.get(element, pft.text_path)
        m = re.search(pft.regex, text) if isinstance(text, str) else None
        if m and m.groups():
            out["page"] = _int(m.group(1), f"{where}.page (from text)")
    if out.get("chunkId") is None:
        out["chunkId"] = index  # a deterministic handle: the passage's rank in THIS reply (documented)
    for name in ("document", "text"):
        if name in item.fields and not out.get(name):
            raise MappingError(f"{where}.{name} is missing in the reply")
    if kind in ("retrieved", "context") and not isinstance(out.get("text"), str):
        raise MappingError(f"{where}.text is missing in the reply")
    return out


def _items(kind: str, cfg: AdapterConfig, body: Any) -> list[dict[str, Any]] | None:
    """None = the target did not give the list (absent); [] = it gave an empty list."""
    item: ItemMap | None = getattr(cfg.response, kind)
    if item is None:
        return None
    source = item.source or cfg.response.evidence_list
    raw = paths.get(body, source)
    if raw is MISSING or raw is None:
        return None
    if not isinstance(raw, list):
        raise MappingError(f"'{source}' must be a list in the reply, got {type(raw).__name__}")
    rows = []
    for i, element in enumerate(raw, start=1):
        if not isinstance(element, dict):
            raise MappingError(f"{kind}[{i - 1}] must be an object, got {type(element).__name__}")
        mapped = _map_item(kind, item, element, i, cfg)
        if kind == "context":
            mapped = {"n": i, **mapped}
        rows.append(mapped)
    return rows


def _normal(text: str) -> str:
    return " ".join(text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').lower().split())


def is_refusal(rules: list[RefusalRule], content: str, body: Any, best_score: float | None) -> bool:
    """Rules combine with OR. No rules: never a refusal (documented as unsafe for the audit's refusal checks)."""
    for r in rules:
        if r.starts_with is not None:
            head = _normal(content)
            if any(head.startswith(_normal(p)) for p in r.starts_with):
                return True
        elif r.matches is not None:
            if re.search(r.matches, content, re.IGNORECASE):
                return True
        elif r.path is not None:
            value = paths.get(body, r.path)
            if value is not MISSING and ((r.truthy is True and bool(value)) or (r.truthy is False and not value)
                                         or ("equals" in r.model_fields_set and value == r.equals)):
                return True
        elif r.empty is not None:
            value = paths.get(body, r.empty)
            if value is MISSING or value is None or (isinstance(value, (list, dict, str)) and len(value) == 0):
                return True
        elif r.min_best_score is not None and best_score is not None and best_score < r.min_best_score:
            return True
    return False


def normalise(cfg: AdapterConfig, body: Any, include_context: bool) -> dict[str, Any]:
    """The audit reply (without latencyMs/queryId): {content, refused, citations, retrieved|None, context|None}."""
    resp = cfg.response
    content = paths.first_of(body, resp.content)
    if content is MISSING or content is None:
        first = resp.content if isinstance(resp.content, str) else resp.content[0]
        raise MappingError(f"the reply has no answer at '{first}'")
    if not isinstance(content, str):
        raise MappingError(f"the answer must be text, got {type(content).__name__}")
    if not content.strip():
        raise MappingError("the answer is empty")

    citations = _items("citations", cfg, body)
    retrieved = _items("retrieved", cfg, body)
    context = _items("context", cfg, body)
    scores = [r["similarity"] for r in retrieved or [] if r.get("similarity") is not None] or [c["score"] for c in citations or [] if c.get("score") is not None]
    refused = is_refusal(resp.refusal, content, body, max(scores) if scores else None)
    return {
        "content": content,
        "refused": refused,
        "citations": [] if refused or citations is None else [_citation(c) for c in citations],  # a refusal carries no citations
        "retrieved": [_retrieved(r) for r in retrieved] if include_context and retrieved is not None else None,
        "context": [_context(c) for c in context] if include_context and context is not None else None,
    }


def _citation(c: dict) -> dict:
    return {"document": c["document"], "page": c.get("page"), "policyId": c.get("policyId"), "section": c.get("section"),
            "chunkId": c["chunkId"], "score": c.get("score")}


def _retrieved(r: dict) -> dict:
    return {"chunkId": r["chunkId"], "page": r.get("page"), "pageEnd": r.get("pageEnd", r.get("page")), "similarity": r.get("similarity"),
            "sectionPath": r.get("sectionPath"), "text": r["text"]}


def _context(c: dict) -> dict:
    return {"n": c["n"], "chunkId": c["chunkId"], "document": c["document"], "page": c.get("page"), "policyId": c.get("policyId"),
            "section": c.get("section"), "text": c["text"]}


def normalise_hook_reply(cfg: AdapterConfig, reply: Any, include_context: bool) -> dict[str, Any]:
    """A hook's parse_response returns an audit-shaped dict; validate it with the SAME rules as the declarative mapping."""
    if not isinstance(reply, dict):
        raise MappingError("the hook's parse_response must return an object")
    content = reply.get("content")
    if not isinstance(content, str) or not content.strip():
        raise MappingError("the hook's reply needs a non-empty 'content' text")
    out: dict[str, Any] = {"content": content, "refused": bool(reply.get("refused", False))}

    def rows(kind: str, fields: set[str]) -> list[dict] | None:
        raw = reply.get(kind)
        if raw is None:
            return None
        if not isinstance(raw, list) or not all(isinstance(x, dict) for x in raw):
            raise MappingError(f"the hook's '{kind}' must be a list of objects")
        done = []
        for i, el in enumerate(raw, start=1):
            row = {k: (None if el.get(k) is None else COERCE[k](el[k], f"{kind}[{i - 1}].{k}")) for k in fields if k != "n"}
            if row.get("chunkId") is None:
                row["chunkId"] = i
            if kind == "context":
                row["n"] = i
            for name in ("document", "text"):
                if name in fields and not row.get(name):
                    raise MappingError(f"{kind}[{i - 1}].{name} is missing in the hook's reply")
            done.append(row)
        return done

    citations = rows("citations", {"document", "page", "policyId", "section", "chunkId", "score"})
    retrieved = rows("retrieved", {"chunkId", "page", "pageEnd", "similarity", "sectionPath", "text"})
    context = rows("context", {"n", "chunkId", "document", "page", "policyId", "section", "text"})
    out["citations"] = [] if out["refused"] or citations is None else [_citation(c) for c in citations]
    out["retrieved"] = [_retrieved(r) for r in retrieved] if include_context and retrieved is not None else None
    out["context"] = [_context(c) for c in context] if include_context and context is not None else None
    return out

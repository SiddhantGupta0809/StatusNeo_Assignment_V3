"""What an adapter exposes and what that means for the AI Audit App's checks (shown by GET /rag/<slug>/info and in the README)."""
from __future__ import annotations

import re

from core.config import AdapterConfig


def _host(url: str) -> str:
    m = re.match(r"^(?:https?://)?([^/]*)", url)
    host = m.group(1) if m else ""
    return "(set by an environment variable)" if not host or "{{" in host else host


def mapping_summary(cfg: AdapterConfig) -> dict:
    r = cfg.response
    pages_mapped = any(
        (isinstance(getattr(r, k).fields.get("page"), str) or getattr(r, k).fields.get("page") is not None)
        for k in ("citations", "retrieved", "context") if getattr(r, k) is not None and "page" in getattr(r, k).fields)
    return {
        "upstream": {"host": _host(cfg.upstream.url), "method": cfg.upstream.method, "timeoutSeconds": cfg.upstream.timeout_s,
                     "retryStatuses": cfg.upstream.retry.statuses, "twoStepSession": cfg.session is not None},
        "history": "sent (last %d messages)" % cfg.history.max_turns if "history" in str(cfg.upstream.body) or "messages" in str(cfg.upstream.body) else "ignored",
        "refusalRules": [next(k for k in ("starts_with", "matches", "path", "empty", "min_best_score") if getattr(rule, k) is not None) for rule in r.refusal] or ["none (refused is always false)"],
        "evidence": {"citations": cfg.has_evidence("citations"), "retrieved": cfg.has_evidence("retrieved"), "context": cfg.has_evidence("context"),
                     "pageNumbers": pages_mapped or r.page_from_text is not None, "pageFromTextHeuristic": r.page_from_text is not None},
        "hook": None if cfg.hook is None else [n for n in ("build_request", "parse_response") if callable(getattr(cfg.hook, n, None))],
    }


def implied_checks(cfg: AdapterConfig) -> dict[str, str]:
    """audit check -> what to expect with this mapping (derived from how the audit app scores a bot; see the README table)."""
    ev = mapping_summary(cfg)["evidence"]
    out = {
        "refusal_correctness": "reliable" if cfg.response.refusal else "UNRELIABLE: no refusal rule, so 'refused' is always false",
        "context_precision / context_recall / mrr": "computed from the retrieved list" if ev["retrieved"] else "NOT APPLICABLE: the target does not expose retrieved chunks",
        "retrieval_recall": "computed from the retrieved/context text" if (ev["retrieved"] or ev["context"]) else "FAILS: no chunk text to compare with the expected passage",
        "faithfulness / answer_correctness": "judged against the context text" if ev["context"] else "judged WITHOUT context text: expect weak or failing faithfulness",
    }
    out["citation_accuracy"] = ("by page, or by the same text through the context" if ev["pageNumbers"] and ev["context"] else
                                "by page" if ev["pageNumbers"] else "through the context text only (no page numbers)" if ev["context"] else
                                "FAILS: citations carry no page numbers and there is no context text to match")
    return out

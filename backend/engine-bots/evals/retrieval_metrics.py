"""Retrieval quality for RAG test runs: context precision@k, context recall and MRR. Pure functions, no LLM, no cost.

A retrieved chunk is RELEVANT when it carries the evidence the test question was written from:
  * with the case's source passage (`expectedContext`): the chunk holds at least half of the passage, or lies mostly inside it;
  * without a passage (hand-written case): the chunk's page range contains an expected page.
`retrieved` is the bot's candidate list IN RANK ORDER. With one relevant passage per question, plain precision@k can never exceed
about 1/k, so precision is rank-weighted (the Ragas "context precision@k"): it rewards putting the relevant chunk FIRST.
"""
from __future__ import annotations

from evals.evaluators import CaseInput, containment

RETRIEVAL_K = 6  # the bot's final_k: how many chunks it would use
HOLDS_PASSAGE = 0.50  # the chunk contains at least this share of the source passage ...
INSIDE_PASSAGE = 0.60  # ... or at least this share of the chunk lies inside the passage


def relevance_flags(case: CaseInput, retrieved: list[dict]) -> list[bool]:
    """One flag per retrieved chunk, in rank order."""
    passage = case.expected_context.strip()
    flags = []
    for r in retrieved:
        if passage:
            text = r.get("text") or ""
            flags.append(bool(text) and (containment(passage, text) >= HOLDS_PASSAGE or containment(text, passage) >= INSIDE_PASSAGE))
        else:
            page = r.get("page")
            end = r.get("pageEnd") or page
            flags.append(page is not None and any(int(page) <= p <= int(end) for p in case.expected_pages))
    return flags


def precision_at_k(flags: list[bool], k: int = RETRIEVAL_K) -> float:
    """Rank-weighted precision@k: sum(precision@i for each relevant rank i <= k) / relevant chunks in the top k. 0 if none."""
    top = flags[:k]
    relevant = sum(top)
    if not relevant:
        return 0.0
    hits, total = 0, 0.0
    for i, rel in enumerate(top, 1):
        if rel:
            hits += 1
            total += hits / i
    return total / relevant


def context_recall(case: CaseInput, retrieved: list[dict], k: int = RETRIEVAL_K) -> float | None:
    """Share of the expected evidence present in the top-k chunks (0..1). None when the case defines no evidence."""
    top = retrieved[:k]
    passage = case.expected_context.strip()
    if passage:
        return containment(passage, "\n".join(r.get("text") or "" for r in top))
    pages = case.expected_pages
    if not pages:
        return None
    covered = {p for p in pages for r in top if r.get("page") is not None and int(r["page"]) <= p <= int(r.get("pageEnd") or r["page"])}
    return len(covered) / len(pages)


def first_relevant_rank(flags: list[bool]) -> int | None:
    return next((i for i, rel in enumerate(flags, 1) if rel), None)


def reciprocal_rank(flags: list[bool]) -> float:
    """1 / rank of the first relevant chunk among ALL candidates; 0 if none."""
    rank = first_relevant_rank(flags)
    return 1 / rank if rank else 0.0


def relevant_ranks(flags: list[bool], k: int = RETRIEVAL_K) -> list[int]:
    return [i for i, rel in enumerate(flags[:k], 1) if rel]


def ranking_text(retrieved: list[dict], flags: list[bool], k: int = RETRIEVAL_K) -> str:
    """One line per candidate for the evidence block: rank, relevant mark, pages, similarity, section."""
    lines = []
    for i, (r, rel) in enumerate(zip(retrieved, flags), 1):
        page, end = r.get("page"), r.get("pageEnd") or r.get("page")
        pages = "p.?" if page is None else f"p.{page}" if page == end else f"p.{page}-{end}"
        sim = r.get("similarity")
        lines.append(f"#{i}{'  (top ' + str(k) + ' ends here)' if i == k else ''} {'RELEVANT' if rel else '-       '} {pages} "
                     f"sim={'?' if sim is None else format(sim, '.2f')} {r.get('sectionPath') or ''}".rstrip())
    return "\n".join(lines) or "(no chunks were retrieved)"


def retrieval_record(retrieved: list[dict], flags: list[bool] | None, context: list[dict], k: int = RETRIEVAL_K) -> dict:
    """What is stored with a RAG case result so every metric can be audited: the ranking, relevance and what reached the model."""
    sent = {b.get("chunkId") for b in context if b.get("chunkId") is not None}
    return {"k": k, "items": [
        {"rank": i, "chunkId": r.get("chunkId"), "page": r.get("page"), "pageEnd": r.get("pageEnd"), "similarity": r.get("similarity"),
         "sectionPath": r.get("sectionPath"), "relevant": None if flags is None else flags[i - 1], "sentToModel": r.get("chunkId") in sent}
        for i, r in enumerate(retrieved, 1)]}

"""Hybrid search -> top chunks -> parent expansion -> context blocks (or a refusal)."""
from __future__ import annotations

from dataclasses import dataclass, field

from core import store
from core.bot_config import BotConfig

# Only these chunk types are "pieces of a bigger section". Appendix rows, glossary and contacts
# chunks share one huge level-1 parent, so expanding them would drag in a whole appendix.
_EXPANDABLE = {"text", "faq"}


class ConfigMismatchError(RuntimeError):
    """The bot's config.yaml disagrees with the knowledge_bases row (e.g. embedding model)."""


@dataclass(frozen=True)
class ContextBlock:
    n: int  # the [n] the model cites
    text: str
    chunk_id: int
    policy_id: str | None
    page: int | None
    section_path: str | None
    similarity: float


@dataclass
class RetrievalResult:
    refused: bool
    best_similarity: float
    blocks: list[ContextBlock] = field(default_factory=list)
    candidate_chunk_ids: list[int] = field(default_factory=list)
    candidate_scores: list[float] = field(default_factory=list)
    candidates: list[store.Hit] = field(default_factory=list)


def ensure_kb_matches_config(kb: store.KnowledgeBase, cfg: BotConfig) -> None:
    """One embedding model per KB. Fail loudly instead of silently comparing different vector spaces."""
    if kb.embedding_model != cfg.embedding_model or kb.embedding_dims != cfg.embedding_dims:
        raise ConfigMismatchError(
            f"{cfg.kb_slug}: config.yaml says {cfg.embedding_model}/{cfg.embedding_dims} but the "
            f"database says {kb.embedding_model}/{kb.embedding_dims}"
        )


def select_context(
    hits: list[store.Hit],
    sections: dict[int, store.SectionRow],
    cfg: BotConfig,
) -> list[ContextBlock]:
    """Top final_k hits, de-duplicated by parent section, expanded to the parent while it fits."""
    r = cfg.retrieval
    blocks: list[ContextBlock] = []
    seen: set[tuple[str, int]] = set()
    used_tokens = 0

    for hit in hits[: r.final_k]:
        expandable = hit.chunk_type in _EXPANDABLE and hit.section_id is not None
        key = ("section", hit.section_id) if expandable else ("chunk", hit.chunk_id)
        if key in seen:
            continue  # another chunk of the same parent section is already in the context
        seen.add(key)

        text, tokens = hit.content, max(1, len(hit.content) // 4)
        parent = sections.get(hit.section_id) if expandable and r.expand_to_parent else None
        if parent and used_tokens + parent.token_count <= r.max_context_tokens:
            text, tokens = parent.content, parent.token_count
        elif used_tokens + tokens > r.max_context_tokens:
            break
        used_tokens += tokens
        blocks.append(
            ContextBlock(
                n=len(blocks) + 1, text=text, chunk_id=hit.chunk_id, policy_id=hit.policy_id,
                page=hit.page_start, section_path=hit.section_path or hit.section_heading,
                similarity=hit.similarity,
            )
        )
    return blocks


def retrieve(conn, kb: store.KnowledgeBase, cfg: BotConfig, query_text: str,
             query_embedding: list[float]) -> RetrievalResult:
    r = cfg.retrieval
    hits = store.search_chunks(conn, kb.kb_id, query_text, query_embedding, r.candidate_k)
    result = RetrievalResult(
        refused=False,
        best_similarity=max((h.similarity for h in hits), default=0.0),
        candidate_chunk_ids=[h.chunk_id for h in hits],
        candidate_scores=[h.similarity for h in hits],
        candidates=hits,
    )
    # Refusal rule: nothing found, or even the best chunk is not similar enough -> do not let an
    # LLM guess.
    if not hits or result.best_similarity < r.min_similarity:
        result.refused = True
        return result

    wanted = [h.section_id for h in hits[: r.final_k]
              if h.chunk_type in _EXPANDABLE and h.section_id is not None]
    sections = store.get_sections(conn, wanted) if r.expand_to_parent and wanted else {}
    result.blocks = select_context(hits, sections, cfg)
    return result

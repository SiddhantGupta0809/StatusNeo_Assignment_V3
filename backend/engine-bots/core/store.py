"""All database access. Parameterised SQL only: values are never formatted into the query text.

Functions take an open psycopg connection. Writes for one ingestion happen in ONE transaction
(write_ingestion). Every search takes a kb_id: there is no code path that searches all KBs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from core.chunking import ChunkingResult


@dataclass(frozen=True)
class KnowledgeBase:
    kb_id: int
    slug: str
    name: str
    embedding_model: str
    embedding_dims: int
    is_active: bool
    chunking_config: dict


@dataclass(frozen=True)
class Hit:
    chunk_id: int
    document_id: str
    document_title: str
    content: str
    section_heading: str | None
    policy_id: str | None
    page_start: int | None
    page_end: int | None
    chunk_type: str
    section_id: int | None
    section_path: str | None
    similarity: float
    score: float


@dataclass(frozen=True)
class SectionRow:
    section_id: int
    heading: str
    section_path: str
    content: str
    token_count: int


def prepare_connection(conn) -> None:
    """Per-connection setup (pool and CLI): find pgvector's `extensions` schema, then register the type."""
    conn.execute("set search_path = public, extensions")
    register_vector(conn)


# ------------------------------------------------------------------------------- reads
def get_kb(conn, slug: str) -> KnowledgeBase | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """select kb_id, slug, name, embedding_model, embedding_dims, is_active, chunking_config
               from public.knowledge_bases where slug = %s""",
            (slug,),
        )
        row = cur.fetchone()
    return KnowledgeBase(**row) if row else None


def get_bot_id(conn, kb_id: int, bot_name: str | None) -> int | None:
    """The bots row behind a KB: the named bot, otherwise the first bot linked to the KB."""
    with conn.cursor() as cur:
        if bot_name:
            cur.execute("select bot_id from public.bots where bot_name = %s", (bot_name,))
        else:
            cur.execute(
                "select bot_id from public.bot_knowledge_bases where kb_id = %s order by bot_id limit 1",
                (kb_id,),
            )
        row = cur.fetchone()
    return row[0] if row else None


def kb_stats(conn, kb_id: int) -> dict[str, Any]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """select d.id, d.title, d.version, d.page_count, d.created_at,
                      (select count(*) from public.document_chunks c where c.document_id = d.id) as chunks
               from public.documents d
               where d.kb_id = %s and d.is_current and d.status = 'ready'
               order by d.created_at desc limit 1""",
            (kb_id,),
        )
        doc = cur.fetchone()
        cur.execute(
            """select status, finished_at, chunks_created from public.ingestion_runs
               where kb_id = %s and status in ('succeeded', 'skipped')
               order by started_at desc limit 1""",
            (kb_id,),
        )
        run = cur.fetchone()
    return {"document": doc, "lastIngestion": run}


def search_chunks(conn, kb_id: int, query_text: str, embedding: list[float], k: int) -> list[Hit]:
    """Hybrid (keyword + vector) search inside ONE knowledge base."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """select * from public.hybrid_search(
                   query_text => %s::text, query_embedding => %s, filter_kb_id => %s::int,
                   match_count => %s::int)""",
            (query_text, Vector(embedding), kb_id, k),
        )
        rows = cur.fetchall()
    return [
        Hit(
            chunk_id=r["id"], document_id=str(r["document_id"]), document_title=r["document_title"],
            content=r["content"], section_heading=r["section_heading"], policy_id=r["policy_id"],
            page_start=r["page_start"], page_end=r["page_end"], chunk_type=r["chunk_type"],
            section_id=r["section_id"], section_path=r["section_path"],
            similarity=float(r["similarity"]), score=float(r["score"]),
        )
        for r in rows
    ]


def get_sections(conn, section_ids: list[int]) -> dict[int, SectionRow]:
    if not section_ids:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """select section_id, heading, section_path, content, coalesce(token_count, 0) as token_count
               from public.document_sections where section_id = any(%s)""",
            (section_ids,),
        )
        return {r["section_id"]: SectionRow(**r) for r in cur.fetchall()}


def log_query(conn, **f: Any) -> str:
    """Insert one query_logs row. Callers must treat a failure here as non-fatal.

    `web_sources` (the sources a web-search bot used) is only written when given, so RAG logging works before and after migration 004.
    """
    base = ["bot_id", "kb_id", "question", "history_turns", "retrieved_chunk_ids", "similarity_scores", "answer", "refused",
            "model", "prompt_tokens", "completion_tokens", "retrieval_ms", "generation_ms", "total_ms", "error"]
    columns = base + (["web_sources"] if f.get("web_sources") is not None else [])
    params = {c: f.get(c) for c in columns}
    if "web_sources" in params:
        params["web_sources"] = Jsonb(params["web_sources"])
    with conn.cursor() as cur:  # the column list is fixed above, never taken from user input
        cur.execute(
            f"insert into public.query_logs ({', '.join(columns)}) "
            f"values ({', '.join('%(' + c + ')s' for c in columns)}) returning query_id",
            params,
        )
        return str(cur.fetchone()[0])


# ------------------------------------------------------------------------------- ingestion
def find_document(conn, kb_id: int, checksum: str) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "select id, status, is_current from public.documents where kb_id = %s and checksum = %s",
            (kb_id, checksum),
        )
        return cur.fetchone()


def create_run(conn, kb_id: int, chunking_config: dict) -> str:
    with conn.cursor() as cur:
        cur.execute(
            """insert into public.ingestion_runs (kb_id, status, chunking_config)
               values (%s, 'running', %s) returning run_id""",
            (kb_id, Jsonb(chunking_config)),
        )
        return str(cur.fetchone()[0])


def set_run_document(conn, run_id: str, document_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute("update public.ingestion_runs set document_id = %s where run_id = %s",
                    (document_id, run_id))


def finish_run_skipped(conn, run_id: str, document_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """update public.ingestion_runs
               set status = 'skipped', document_id = %s, finished_at = now() where run_id = %s""",
            (document_id, run_id),
        )


def finish_run_failed(conn, run_id: str, error: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """update public.ingestion_runs set status = 'failed', error = %s, finished_at = now()
               where run_id = %s""",
            (error[:2000], run_id),
        )


def begin_document(conn, *, kb_id: int, existing_id: str | None, title: str, version: str,
                   checksum: str, page_count: int, storage_path: str | None) -> str:
    """Create the 'processing' documents row, or reuse the one with the same checksum (re-run)."""
    with conn.cursor() as cur:
        if existing_id:
            cur.execute(
                """update public.documents set status = 'processing', title = %s, version = %s,
                       page_count = %s, storage_path = coalesce(%s, storage_path)
                   where id = %s returning id""",
                (title, version, page_count, storage_path, existing_id),
            )
        else:
            cur.execute(
                """insert into public.documents
                     (kb_id, title, version, checksum, page_count, storage_path, status,
                      source_type, is_current)
                   values (%s, %s, %s, %s, %s, %s, 'processing', 'pdf', false) returning id""",
                (kb_id, title, version, checksum, page_count, storage_path),
            )
        return str(cur.fetchone()[0])


def set_document_status(conn, document_id: str, status: str) -> None:
    with conn.cursor() as cur:
        cur.execute("update public.documents set status = %s where id = %s", (status, document_id))


def write_ingestion(conn, *, kb_id: int, document_id: str, run_id: str, result: ChunkingResult,
                    vectors: list[list[float]], embedding_model: str, tokens_embedded: int,
                    chunking_config: dict, replace_existing: bool) -> None:
    """Sections + chunks + document 'ready' + KB config + run 'succeeded', all in ONE transaction.

    The connection must be in autocommit mode so `conn.transaction()` is a real transaction.
    """
    if len(vectors) != len(result.chunks):
        raise ValueError("number of embeddings does not match number of chunks")

    with conn.transaction():
        with conn.cursor() as cur:
            if replace_existing:  # --force: drop this document's old sections and chunks
                cur.execute("delete from public.document_chunks where document_id = %s", (document_id,))
                cur.execute("delete from public.document_sections where document_id = %s", (document_id,))

            section_ids: dict[int, int] = {}
            for s in result.sections:  # parents come before their children
                cur.execute(
                    """insert into public.document_sections
                         (document_id, kb_id, parent_section_id, level, section_order, heading,
                          section_path, policy_id, content, token_count, page_start, page_end)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning section_id""",
                    (document_id, kb_id,
                     section_ids[s.parent_index] if s.parent_index is not None else None,
                     s.level, s.order, s.heading, s.section_path, s.policy_id, s.content,
                     s.token_count, s.page_start, s.page_end),
                )
                section_ids[s.index] = cur.fetchone()[0]

            cur.executemany(
                """insert into public.document_chunks
                     (document_id, kb_id, section_id, chunk_index, chunk_type, content, embed_text,
                      content_hash, section_heading, policy_id, page_start, page_end, token_count,
                      embedding, embedding_model)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                [
                    (document_id, kb_id, section_ids[c.section_index], c.index, c.chunk_type,
                     c.content, c.embed_text, c.content_hash, c.section_heading, c.policy_id,
                     c.page_start, c.page_end, c.token_count, Vector(vec), embedding_model)
                    for c, vec in zip(result.chunks, vectors)
                ],
            )

            cur.execute(
                "update public.documents set is_current = false where kb_id = %s and id <> %s and is_current",
                (kb_id, document_id),
            )
            cur.execute(
                "update public.documents set status = 'ready', is_current = true where id = %s",
                (document_id,),
            )
            cur.execute(
                "update public.knowledge_bases set chunking_config = %s where kb_id = %s",
                (Jsonb(chunking_config), kb_id),
            )
            cur.execute(
                """update public.ingestion_runs
                   set status = 'succeeded', document_id = %s, chunks_created = %s,
                       sections_created = %s, tokens_embedded = %s, finished_at = now()
                   where run_id = %s""",
                (document_id, len(result.chunks), len(result.sections), tokens_embedded, run_id),
            )

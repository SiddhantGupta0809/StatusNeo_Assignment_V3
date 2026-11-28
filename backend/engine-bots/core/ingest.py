"""Orchestrates one ingestion run. Used by scripts/ingest.py (CLI only: no HTTP endpoint)."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import httpx

from core import embeddings, store
from core.bot_config import BotConfig
from core.chunking import ChunkingResult, build_chunks, get_counter
from core.cleaning import clean_pages
from core.parsing import ParsedPdf, file_checksum, parse_pdf
from core.retrieval import ensure_kb_matches_config
from core.settings import Settings

EMBEDDING_USD_PER_MILLION_TOKENS = 0.02  # text-embedding-3-small

Log = Callable[[str], None]


@dataclass
class Prepared:
    pdf: ParsedPdf
    result: ChunkingResult
    pages_used: list[int] = field(default_factory=list)


@dataclass
class IngestSummary:
    status: str  # succeeded | skipped
    run_id: str
    document_id: str
    sections: int = 0
    chunks: int = 0
    tokens_embedded: int = 0
    seconds: float = 0.0

    @property
    def estimated_cost_usd(self) -> float:
        return self.tokens_embedded * EMBEDDING_USD_PER_MILLION_TOKENS / 1_000_000


def prepare(pdf_path: Path, cfg: BotConfig) -> Prepared:
    """Parse -> clean -> chunk. The SAME code runs for --dry-run and for the real ingestion."""
    pdf = parse_pdf(pdf_path)
    lines = clean_pages(pdf.pages, cfg.cleaning.drop_first_page, cfg.cleaning.drop_page_titles)
    result = build_chunks(lines, cfg.document_title, cfg.chunking, cfg.special_sections)
    return Prepared(pdf=pdf, result=result, pages_used=sorted({ln.page for ln in lines}))


def preview_stats(prepared: Prepared, cfg: BotConfig) -> dict:
    chunks = prepared.result.chunks
    tokens = [c.token_count for c in chunks] or [0]
    by_type: dict[str, int] = {}
    for c in chunks:
        by_type[c.chunk_type] = by_type.get(c.chunk_type, 0) + 1
    pages = prepared.pages_used
    return {
        "pdf_pages": prepared.pdf.page_count,
        "pages_covered": f"{pages[0]}-{pages[-1]} ({len(pages)} pages)" if pages else "none",
        "sections": len(prepared.result.sections),
        "sections_by_level": {
            lvl: sum(1 for s in prepared.result.sections if s.level == lvl) for lvl in (1, 2)
        },
        "chunks": len(chunks),
        "chunks_by_type": by_type,
        "tokens_min": min(tokens),
        "tokens_avg": round(sum(tokens) / max(len(tokens), 1), 1),
        "tokens_max": max(tokens),
        "tokenizer_exact": get_counter(cfg.chunking.tokenizer).exact,
    }


def write_preview(prepared: Prepared, path: Path) -> None:
    sections = {s.index: s for s in prepared.result.sections}
    with open(path, "w", encoding="utf-8") as fh:
        for c in prepared.result.chunks:
            sec = sections[c.section_index]
            fh.write(json.dumps({
                "index": c.index, "chunk_type": c.chunk_type, "policy_id": c.policy_id,
                "section_path": sec.section_path, "section_heading": c.section_heading,
                "pages": [c.page_start, c.page_end], "tokens": c.token_count,
                "content": c.content, "embed_text": c.embed_text,
            }, ensure_ascii=False) + "\n")


def upload_pdf(settings: Settings, kb_slug: str, checksum: str, pdf_path: Path) -> str:
    """Upload the original PDF to the private 'policy-documents' bucket. Returns the object path."""
    if not (settings.supabase_url and settings.supabase_service_role_key):
        raise RuntimeError("--upload needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env")
    object_path = f"{kb_slug}/{checksum}.pdf"
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/policy-documents/{object_path}"
    resp = httpx.post(
        url,
        content=pdf_path.read_bytes(),
        headers={
            "Authorization": f"Bearer {settings.supabase_service_role_key}",
            "Content-Type": "application/pdf",
            "x-upsert": "true",
        },
        timeout=60.0,
    )
    if resp.status_code >= 300:
        raise RuntimeError(f"Storage upload failed (HTTP {resp.status_code}): {resp.text[:200]}")
    return object_path


def run_ingestion(conn, cfg: BotConfig, pdf_path: Path, *, force: bool = False,
                  upload: bool = False, settings: Settings, log: Log = print) -> IngestSummary:
    """Real ingestion. `conn` must be an autocommit psycopg connection with pgvector registered."""
    started = time.perf_counter()
    kb = store.get_kb(conn, cfg.kb_slug)
    if kb is None:
        raise RuntimeError(f"Knowledge base '{cfg.kb_slug}' not found. Run migration 002 first.")
    ensure_kb_matches_config(kb, cfg)

    snapshot = cfg.chunking_snapshot()
    checksum = file_checksum(pdf_path)
    existing = store.find_document(conn, kb.kb_id, checksum)

    run_id = store.create_run(conn, kb.kb_id, snapshot)
    if existing and existing["status"] == "ready" and not force:
        store.finish_run_skipped(conn, run_id, str(existing["id"]))
        log("Same file is already ingested and ready: skipped (use --force to rebuild).")
        return IngestSummary("skipped", run_id, str(existing["id"]), seconds=time.perf_counter() - started)

    document_id: str | None = None
    prior_status = existing["status"] if existing else None
    try:
        log("Parsing, cleaning and chunking ...")
        prepared = prepare(pdf_path, cfg)
        n_chunks, n_sections = len(prepared.result.chunks), len(prepared.result.sections)
        log(f"  {n_sections} sections, {n_chunks} chunks")

        storage_path = upload_pdf(settings, cfg.kb_slug, checksum, pdf_path) if upload else None
        if upload:
            log(f"  uploaded to storage: policy-documents/{storage_path}")

        document_id = store.begin_document(
            conn, kb_id=kb.kb_id, existing_id=str(existing["id"]) if existing else None,
            title=cfg.document_title, version=_version_from_name(pdf_path),
            checksum=checksum, page_count=prepared.pdf.page_count, storage_path=storage_path,
        )
        store.set_run_document(conn, run_id, document_id)

        log(f"Embedding {n_chunks} chunks with {kb.embedding_model} ...")
        emb = embeddings.embed_texts([c.embed_text for c in prepared.result.chunks], kb.embedding_model)
        bad = [len(v) for v in emb.vectors if len(v) != kb.embedding_dims]
        if bad:
            raise RuntimeError(f"embedding dimension {bad[0]} does not match the KB ({kb.embedding_dims})")

        log("Writing to the database (one transaction) ...")
        store.write_ingestion(
            conn, kb_id=kb.kb_id, document_id=document_id, run_id=run_id, result=prepared.result,
            vectors=emb.vectors, embedding_model=kb.embedding_model, tokens_embedded=emb.tokens,
            chunking_config=snapshot, replace_existing=existing is not None,
        )
    except Exception as exc:
        # The transaction (if any) has rolled back. Record the failure separately.
        store.finish_run_failed(conn, run_id, f"{type(exc).__name__}: {exc}")
        if document_id:
            store.set_document_status(conn, document_id, prior_status or "failed")
        raise

    return IngestSummary("succeeded", run_id, document_id, n_sections, n_chunks, emb.tokens,
                         time.perf_counter() - started)


def run_test_query(conn, cfg: BotConfig, text: str, top: int = 5) -> list[store.Hit]:
    """Embed `text`, run hybrid_search and return the top chunks. Never calls the LLM."""
    kb = store.get_kb(conn, cfg.kb_slug)
    if kb is None:
        raise RuntimeError(f"Knowledge base '{cfg.kb_slug}' not found. Run migration 002 first.")
    ensure_kb_matches_config(kb, cfg)
    vec = embeddings.embed_query(text, kb.embedding_model)
    return store.search_chunks(conn, kb.kb_id, text, vec, top)


def _version_from_name(path: Path) -> str:
    m = re.search(r"v(\d+(?:\.\d+)*)", path.stem, re.IGNORECASE)
    return f"v{m.group(1)}" if m else "v1.0"

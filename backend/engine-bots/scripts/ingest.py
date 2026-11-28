"""Ingestion CLI. Runs on your laptop (or `railway run`) and writes to Supabase.

  python -m scripts.ingest --bot company_hr_policy --dry-run
  python -m scripts.ingest --bot company_hr_policy --upload
  python -m scripts.ingest --bot company_hr_policy --test-query "How many sick leave days do I get?"
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg

from core import ingest, store
from core.bot_config import BotConfigError, load_bot_config
from core.embeddings import NotConfiguredError, ProviderError
from core.settings import get_settings

ROOT = Path(__file__).resolve().parent.parent
RAG_ROOT = ROOT / "rag"


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m scripts.ingest", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bot", required=True, help="bot folder name under rag/, e.g. company_hr_policy")
    p.add_argument("--pdf", type=Path, help="PDF to ingest (default: the only PDF in the bot's data/ folder)")
    p.add_argument("--dry-run", action="store_true",
                   help="parse, clean and chunk only: no OpenAI calls, no database writes")
    p.add_argument("--force", action="store_true", help="rebuild even if the same file is already ingested")
    p.add_argument("--upload", action="store_true", help="also upload the PDF to the private Storage bucket")
    p.add_argument("--test-query", metavar="TEXT", help="embed TEXT and print the top 5 chunks (no LLM)")
    return p.parse_args(argv)


def _default_pdf(bot_dir: Path) -> Path:
    pdfs = sorted((bot_dir / "data").glob("*.pdf"))
    if len(pdfs) != 1:
        raise SystemExit(f"Expected exactly one PDF in {bot_dir / 'data'} (found {len(pdfs)}); use --pdf.")
    return pdfs[0]


def _connect(settings):
    if not settings.conninfo:
        raise SystemExit("DATABASE_URL is not set (copy .env.example to .env).")
    # autocommit: each statement commits on its own, and conn.transaction() is a real transaction
    # prepare_threshold=None: safe behind Supabase's pooler
    conn = psycopg.connect(settings.conninfo, autocommit=True, prepare_threshold=None)
    store.prepare_connection(conn)
    return conn


def _print_dry_run(prepared: ingest.Prepared, cfg, preview_path: Path) -> None:
    stats = ingest.preview_stats(prepared, cfg)
    print("\nDRY RUN: nothing was sent to OpenAI or written to the database.\n")
    print(f"  PDF pages           : {stats['pdf_pages']}")
    print(f"  Pages covered       : {stats['pages_covered']}")
    print(f"  Sections            : {stats['sections']}  (policies/appendices: "
          f"{stats['sections_by_level'][1]}, subsections: {stats['sections_by_level'][2]})")
    print(f"  Chunks              : {stats['chunks']}")
    for kind, n in sorted(stats["chunks_by_type"].items()):
        print(f"      {kind:<10} {n}")
    print(f"  Tokens per chunk    : min {stats['tokens_min']}, avg {stats['tokens_avg']}, max {stats['tokens_max']}")
    if not stats["tokenizer_exact"]:
        print("  (tiktoken vocabulary unavailable offline: token counts are estimates)")
    print(f"  Preview written to  : {preview_path}")


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    bot_dir = RAG_ROOT / args.bot
    try:
        cfg = load_bot_config(bot_dir)
    except BotConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2
    pdf_path = args.pdf or _default_pdf(bot_dir)
    settings = get_settings()

    if args.dry_run:
        prepared = ingest.prepare(pdf_path, cfg)
        preview = bot_dir / "chunks_preview.jsonl"
        ingest.write_preview(prepared, preview)
        _print_dry_run(prepared, cfg, preview)
        return 0

    conn = _connect(settings)
    try:
        # --test-query on its own only searches; with --upload/--force (or no --test-query) it ingests first
        if not args.test_query or args.upload or args.force:
            _print_summary(ingest.run_ingestion(conn, cfg, pdf_path, force=args.force,
                                                upload=args.upload, settings=settings))
        if args.test_query:
            _print_hits(ingest.run_test_query(conn, cfg, args.test_query))
        return 0
    except (NotConfiguredError, ProviderError, RuntimeError, psycopg.Error) as exc:
        print(f"\nIngestion failed: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def _print_summary(s: ingest.IngestSummary) -> None:
    print(f"\nIngestion {s.status.upper()}")
    print(f"  Run id           : {s.run_id}")
    print(f"  Document id      : {s.document_id}")
    if s.status == "succeeded":
        print(f"  Sections         : {s.sections}")
        print(f"  Chunks           : {s.chunks}")
        print(f"  Tokens embedded  : {s.tokens_embedded}")
        print(f"  Estimated cost   : ${s.estimated_cost_usd:.6f}")
    print(f"  Duration         : {s.seconds:.1f}s")


def _print_hits(hits) -> None:
    print(f"\nTop {len(hits[:5])} chunks (no LLM call):")
    for i, h in enumerate(hits[:5], 1):
        page = f"p.{h.page_start}" if h.page_start else "p.?"
        print(f"\n  {i}. similarity {h.similarity:.3f}  rank-score {h.score:.4f}  [{h.chunk_type}]  {page}")
        print(f"     {h.section_path or h.section_heading}")
        print(f"     {h.content[:160].replace(chr(10), ' ')}")


if __name__ == "__main__":
    sys.exit(main())

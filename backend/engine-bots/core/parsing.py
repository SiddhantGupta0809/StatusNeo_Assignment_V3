"""PDF -> Markdown, one entry per page (so every block keeps its page number)."""
from __future__ import annotations

import contextlib
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Page:
    number: int  # 1-based, as printed in the PDF
    markdown: str


@dataclass(frozen=True)
class ParsedPdf:
    pages: list[Page]
    checksum: str  # SHA-256 of the file

    @property
    def page_count(self) -> int:
        return len(self.pages)


def file_checksum(path: Path | str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_pdf(path: Path | str) -> ParsedPdf:
    """Convert a PDF to Markdown with pymupdf4llm, one Markdown string per page."""
    import pymupdf4llm  # imported here so unit tests that never parse a PDF stay light

    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF not found: {path}")

    # pymupdf4llm prints progress / OCR notices to stdout; keep the CLI output clean.
    with contextlib.redirect_stdout(io.StringIO()):
        chunks = pymupdf4llm.to_markdown(str(path), page_chunks=True)

    pages = [Page(number=i, markdown=c["text"]) for i, c in enumerate(chunks, start=1)]
    return ParsedPdf(pages=pages, checksum=file_checksum(path))

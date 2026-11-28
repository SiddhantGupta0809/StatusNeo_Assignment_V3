"""Page Markdown -> clean lines.

Removes the cover page, document control page, table of contents, repeated page
headers/footers and "Page X of Y" lines, then normalises the text. pymupdf4llm
often glues several clauses onto one line, so those are split apart again here.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from core.parsing import Page


@dataclass(frozen=True)
class Line:
    page: int
    text: str
    marker: int = 0  # number of leading '#' on the original Markdown heading (0 = not a heading)


_PAGE_X_OF_Y = re.compile(r"^page\s+\d+\s+of\s+\d+$", re.IGNORECASE)
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BOLD_CLAUSE_START = re.compile(r"(?<=[^\s#\-*•])[ \t]+(\*\*\d+(?:\.\d+)+[ *])")  # "... text. **1.4.5 Title"
_BOLD_TERM_START = re.compile(r"(?<=[^\s#\-*•])[ \t]+(\*\*[^*\n]{1,80}:\*\*)")  # "... text. **Term:** def"
_HYPHEN_BREAK = re.compile(r"(?<=[a-z])-\n(?=[a-z])")
_BULLET = re.compile(r"^(?:[-*•]\s+)+")

# Lines in the first/last few lines of a page that repeat across pages are headers/footers.
_EDGE_LINES = (3, 4)  # (top, bottom)
_MIN_REPEAT_PAGES = 3


def _join_wrapped_email(m: re.Match[str]) -> str:
    # "security.emergency@nexora.examp<br>le": an address that wrapped inside a table cell
    return m.group(0) if re.search(r"\.(example|com|org|net|in)$", m.group(1)) else m.group(1) + m.group(2)


def _strip_inline(text: str) -> str:
    text = re.sub(r"(@[\w.\-]*)<br>(\w{1,4})(?=[\s|]|$)", _join_wrapped_email, text)
    text = text.replace("<br>", " ").replace("**", "").replace("__", "")
    return re.sub(r"[ \t]+", " ", text).strip()


def _norm_edge(text: str) -> str:
    """Normalise a header/footer line so 'Page 7 of 40' and 'Page 8 of 40' compare equal."""
    text = re.sub(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b", "ID", _strip_inline(text))  # 'POL-FIN-004' ~ 'POL-HR-001'
    return re.sub(r"\d+", "#", text).lower()


def _title_of(markdown: str) -> str | None:
    for raw in markdown.splitlines():
        m = _HEADING.match(raw.strip())
        if m and len(m.group(1)) <= 2:
            return _strip_inline(m.group(2))
    return None


def select_content_pages(
    pages: list[Page], drop_first_page: bool, drop_page_titles: list[str]
) -> list[Page]:
    """Drop the cover, the document control page(s) and the table of contents (all its pages)."""
    drop_titles = [t.lower() for t in drop_page_titles]
    kept: list[Page] = []
    previous_dropped = False
    for idx, page in enumerate(pages):
        title = (_title_of(page.markdown) or "").lower()
        has_h1 = _title_of(page.markdown) is not None
        dropped = (
            (idx == 0 and drop_first_page)
            or any(t and t in title for t in drop_titles)
            # a continuation page (no heading of its own) right after a dropped page, e.g. a long TOC
            or (previous_dropped and not has_h1)
        )
        previous_dropped = dropped
        if not dropped:
            kept.append(page)
    return kept


def _repeated_edge_patterns(pages: list[Page]) -> set[str]:
    counts: Counter[str] = Counter()
    for page in pages:
        lines = [ln for ln in page.markdown.splitlines() if ln.strip()]
        edge = lines[: _EDGE_LINES[0]] + lines[-_EDGE_LINES[1] :]
        counts.update({_norm_edge(ln) for ln in edge if _norm_edge(ln)})
    threshold = max(_MIN_REPEAT_PAGES, len(pages) // 4)
    return {pattern for pattern, n in counts.items() if n >= threshold}


def clean_pages(
    pages: list[Page],
    drop_first_page: bool = True,
    drop_page_titles: list[str] | None = None,
) -> list[Line]:
    """Return the cleaned lines of the real content, each tagged with its page number."""
    if drop_page_titles is None:
        drop_page_titles = ["Document Control", "Table of Contents"]

    content = select_content_pages(pages, drop_first_page, drop_page_titles)
    repeated = _repeated_edge_patterns(content)

    lines: list[Line] = []
    for page in content:
        raw_lines = [ln for ln in page.markdown.splitlines()]
        non_empty = [i for i, ln in enumerate(raw_lines) if ln.strip()]
        edge_idx = set(non_empty[: _EDGE_LINES[0]] + non_empty[-_EDGE_LINES[1] :])

        kept: list[str] = []
        for i, raw in enumerate(raw_lines):
            plain = _strip_inline(raw)
            if not plain:
                kept.append("")
                continue
            if _PAGE_X_OF_Y.match(plain):
                continue
            if i in edge_idx and _norm_edge(raw) in repeated:
                continue
            kept.append(raw.rstrip())

        text = "\n".join(kept)
        text = _HYPHEN_BREAK.sub("", text)  # "multi-\nfactor" -> "multifactor"
        text = _BOLD_CLAUSE_START.sub(r"\n\1", text)  # split glued clauses
        text = _BOLD_TERM_START.sub(r"\n\1", text)  # split glued glossary terms

        for raw in text.splitlines():
            stripped = raw.strip()
            if not stripped:
                continue
            marker = 0
            m = _HEADING.match(stripped)
            if m:
                marker, stripped = len(m.group(1)), m.group(2)
            elif not stripped.startswith("|"):
                stripped = _BULLET.sub("", stripped)
            if stripped.startswith("|"):
                cells = [_strip_inline(c) for c in stripped.strip().strip("|").split("|")]
                if all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c):
                    continue  # table separator row
                lines.append(Line(page.number, "| " + " | ".join(cells) + " |", 0))
                continue
            text_line = _strip_inline(stripped)
            if text_line:
                lines.append(Line(page.number, text_line, marker))
    return lines

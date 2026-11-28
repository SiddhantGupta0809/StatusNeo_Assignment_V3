"""Cleaned lines -> section tree (parents) + child chunks.

Strategy: structure-aware + parent/child + contextual headers.
  * level-1 section  = a policy or an appendix           (document_sections, level 1)
  * level-2 section  = a subsection such as "Timelines"  (document_sections, level 2, the PARENT)
  * chunk            = a small piece of a subsection     (document_chunks, the CHILD that is embedded)
A chunk never crosses a policy boundary, FAQ / table / glossary / contacts content gets its
own chunk types, and every chunk is embedded with a contextual header:
    "{document_title} > {section_path}\\n{content}"
Nothing here knows about a particular bot: every setting comes from BotConfig.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache

from core.bot_config import ChunkingConfig, SpecialSections
from core.cleaning import Line

_POLICY_ID = re.compile(r"POL-[A-Z]+-\d{3}")
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(.*)$", re.DOTALL)
_FAQ_QUESTION = re.compile(r"^(?:\d+(?:\.\d+)*\s+)?Q[:.]\s")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_GLOSSARY_ENTRY = re.compile(r"^([^:|]{1,80}):\s+\S")
_TABLE_ROWS_PER_CHUNK = 5
_GLOSSARY_TERMS_PER_CHUNK = 3


# ----------------------------------------------------------------------------- tokens
class TokenCounter:
    """tiktoken when it can be loaded; a ~4 characters per token estimate otherwise."""

    def __init__(self, name: str) -> None:
        try:
            import tiktoken

            self._enc = tiktoken.get_encoding(name)
        except Exception:  # offline machine with no cached vocabulary
            self._enc = None

    @property
    def exact(self) -> bool:
        return self._enc is not None

    def count(self, text: str) -> int:
        if not text:
            return 0
        if self._enc is None:
            return math.ceil(len(text) / 4)
        return len(self._enc.encode(text, disallowed_special=()))


@lru_cache(maxsize=4)
def get_counter(name: str) -> TokenCounter:
    return TokenCounter(name)


# ----------------------------------------------------------------------------- results
@dataclass
class Section:
    index: int
    parent_index: int | None
    level: int
    order: int
    heading: str
    section_path: str
    policy_id: str | None
    content: str
    token_count: int
    page_start: int | None
    page_end: int | None


@dataclass
class Chunk:
    index: int
    section_index: int
    chunk_type: str
    content: str
    embed_text: str
    section_heading: str
    policy_id: str | None
    page_start: int | None
    page_end: int | None
    token_count: int
    content_hash: str


@dataclass
class ChunkingResult:
    sections: list[Section] = field(default_factory=list)
    chunks: list[Chunk] = field(default_factory=list)


# ----------------------------------------------------------------------------- parsing lines
@dataclass
class _Atom:
    """One clause (or FAQ item, or paragraph) plus the sub-heading it sits under."""

    text: str
    page: int
    h3: str | None
    tokens: int = 0


@dataclass
class _Part:
    heading: str
    atoms: list[_Atom]
    page_start: int


@dataclass
class _Unit:
    """A subsection (or several small ones merged) that becomes one parent section."""

    parts: list[_Part]
    is_faq: bool = False
    tokens: int = 0

    @property
    def heading(self) -> str:
        return " & ".join(p.heading for p in self.parts)

    @property
    def atoms(self) -> list[_Atom]:
        return [a for p in self.parts for a in p.atoms]


@dataclass
class _Top:
    """A level-1 block: a policy, the intro, or an appendix."""

    title: str
    page: int
    lines: list[Line] = field(default_factory=list)  # every line after the heading
    preamble: list[Line] = field(default_factory=list)  # lines before the first subsection
    subsections: list[tuple[str, int, list[Line]]] = field(default_factory=list)


def _depth(text: str) -> tuple[int, str]:
    m = _NUMBERED.match(text)
    if not m:
        return 0, text
    return m.group(1).count(".") + 1, m.group(2)


def _is_heading_text(text: str) -> bool:
    return " – " in text and not text.endswith((".", "?", ":")) and len(text) <= 140


def _classify(line: Line) -> str:
    """'h1' | 'h2' | 'h3' | 'clause' | 'table' | 'text'"""
    text = line.text
    if text.startswith("|"):
        return "table"
    depth, _ = _depth(text)
    if 1 <= line.marker <= 2:
        return "h1"
    if line.marker >= 3:
        return "h3" if depth >= 3 else "h2"
    # pymupdf4llm sometimes loses the heading marker (after a page break or inside a list)
    if depth in (2, 3) and _is_heading_text(text):
        return "h2" if depth == 2 else "h3"
    if depth >= 3:
        return "clause"
    return "text"


def _short_heading(text: str) -> str:
    _, rest = _depth(text)
    return rest.split(" – ", 1)[1].strip() if " – " in rest else rest.strip()


def _split_tops(lines: list[Line]) -> list[_Top]:
    tops: list[_Top] = []
    current: _Top | None = None
    sub: tuple[str, int, list[Line]] | None = None
    for line in lines:
        kind = _classify(line)
        if kind == "h1":
            _, title = _depth(line.text)
            current = _Top(title=title.strip(), page=line.page)
            tops.append(current)
            sub = None
            continue
        if current is None:
            continue  # text before the first heading is not part of any policy
        if kind == "h2":
            sub = (_short_heading(line.text), line.page, [])
            current.subsections.append(sub)
            current.lines.append(line)
            continue
        current.lines.append(line)
        (sub[2] if sub else current.preamble).append(line)
    return tops


def _atoms_from_lines(lines: list[Line], counter: TokenCounter) -> list[_Atom]:
    atoms: list[_Atom] = []
    h3: str | None = None
    for line in lines:
        kind = _classify(line)
        if kind == "h3":
            h3 = _short_heading(line.text)
            continue
        if kind == "clause" or not atoms or atoms[-1].h3 != h3:
            atoms.append(_Atom(line.text, line.page, h3))
        else:  # continuation (e.g. the "A:" line of a FAQ, a wrapped paragraph)
            atoms[-1].text += "\n" + line.text
    for atom in atoms:
        atom.tokens = counter.count(atom.text)
    return atoms


def _render_atoms(atoms: list[_Atom]) -> str:
    out: list[str] = []
    last_h3: str | None = None
    for atom in atoms:
        if atom.h3 and atom.h3 != last_h3:
            out.append(atom.h3)
        last_h3 = atom.h3
        out.append(atom.text)
    return "\n".join(out)


def _render_unit(unit: _Unit) -> str:
    return "\n".join(f"{p.heading}\n{_render_atoms(p.atoms)}".rstrip() for p in unit.parts)


def _matches(title: str, patterns: list[str]) -> bool:
    low = title.lower()
    return any(p.lower() in low for p in patterns)


# ----------------------------------------------------------------------------- splitting long text
def _split_long_text(text: str, counter: TokenCounter, target: int, max_tokens: int) -> list[str]:
    """Split on paragraphs, then sentences, then words, aiming for `target` tokens per piece."""
    pieces: list[str] = []
    for paragraph in text.split("\n"):
        for sentence in _SENTENCE_END.split(paragraph):
            if not sentence.strip():
                continue
            if counter.count(sentence) <= max_tokens:
                pieces.append(sentence.strip())
            else:  # one enormous sentence: split on words
                words, buf = sentence.split(), []
                for word in words:
                    buf.append(word)
                    if counter.count(" ".join(buf)) >= target:
                        pieces.append(" ".join(buf))
                        buf = []
                if buf:
                    pieces.append(" ".join(buf))
    merged: list[str] = []
    buf_text = ""
    for piece in pieces:
        candidate = f"{buf_text} {piece}".strip() if buf_text else piece
        if buf_text and counter.count(candidate) > target:
            merged.append(buf_text)
            buf_text = piece
        else:
            buf_text = candidate
    if buf_text:
        merged.append(buf_text)
    return merged


def _pack_atoms(atoms: list[_Atom], counter: TokenCounter, cfg: ChunkingConfig) -> list[list[_Atom]]:
    """Group clauses into chunks of about target_tokens, with overlap inside this subsection only."""
    expanded: list[_Atom] = []
    for atom in atoms:
        if atom.tokens > cfg.max_tokens:
            for piece in _split_long_text(atom.text, counter, cfg.target_tokens, cfg.max_tokens):
                expanded.append(_Atom(piece, atom.page, atom.h3, counter.count(piece)))
        else:
            expanded.append(atom)

    chunks: list[list[_Atom]] = []
    cur: list[_Atom] = []
    cur_tokens = 0
    for atom in expanded:
        total = cur_tokens + atom.tokens
        h3_changed = bool(cur) and atom.h3 != cur[-1].h3
        flush = bool(cur) and (
            total > cfg.max_tokens
            or (total > cfg.target_tokens and cur_tokens >= cfg.min_tokens)
            or (h3_changed and cur_tokens >= cfg.min_tokens)
        )
        if flush:
            chunks.append(cur)
            carry: list[_Atom] = []
            if not h3_changed:  # overlap never crosses a sub-heading
                carried = 0
                for prev in reversed(cur):
                    if carried + prev.tokens > cfg.overlap_tokens:
                        break
                    carry.insert(0, prev)
                    carried += prev.tokens
            while carry and sum(a.tokens for a in carry) + atom.tokens > cfg.max_tokens:
                carry.pop(0)
            cur = carry
            cur_tokens = sum(a.tokens for a in cur)
        cur.append(atom)
        cur_tokens += atom.tokens
    if cur:
        chunks.append(cur)
    return chunks


# ----------------------------------------------------------------------------- tables
def _table_rows(lines: list[Line]) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """(header cells, [(page, row cells)]). A repeated header row (new page) is skipped."""
    headers: list[str] = []
    rows: list[tuple[int, list[str]]] = []
    for line in lines:
        if not line.text.startswith("|"):
            continue
        cells = [c.strip() for c in line.text.strip().strip("|").split("|")]
        if not headers:
            headers = cells
        elif [c.lower() for c in cells] != [h.lower() for h in headers]:
            rows.append((line.page, cells))
    return headers, rows


def _days_sentence(cells: list[str]) -> tuple[str | None, str]:
    """Turn a (Policy ID, Policy, Timeline, Days, Type) row into one readable sentence."""
    if len(cells) >= 5 and _POLICY_ID.fullmatch(cells[0]):
        pid, policy, timeline, days, kind = cells[:5]
        unit = "day" if days.strip() == "1" else "days"
        return pid, f"{policy} ({pid}): {timeline.rstrip('.')} is {days} {kind.lower()} {unit}."
    return None, "; ".join(c for c in cells if c)


# ----------------------------------------------------------------------------- the builder
class _Builder:
    def __init__(
        self,
        document_title: str,
        cfg: ChunkingConfig,
        special: SpecialSections,
        counter: TokenCounter,
    ) -> None:
        self.title = document_title
        self.cfg = cfg
        self.special = special
        self.counter = counter
        self.result = ChunkingResult()

    # -- section / chunk creation
    def _add_section(self, **kw) -> int:
        idx = len(self.result.sections)
        content = kw.pop("content")
        self.result.sections.append(
            Section(index=idx, order=idx + 1, content=content,
                    token_count=self.counter.count(content), **kw)
        )
        return idx

    def _add_chunk(self, section_index: int, chunk_type: str, content: str, path: str,
                   heading: str, policy_id: str | None, pages: list[int]) -> None:
        embed_text = f"{self.title} > {path}\n{content}"
        self.result.chunks.append(
            Chunk(
                index=len(self.result.chunks),
                section_index=section_index,
                chunk_type=chunk_type,
                content=content,
                embed_text=embed_text,
                section_heading=heading,
                policy_id=policy_id,
                page_start=min(pages) if pages else None,
                page_end=max(pages) if pages else None,
                token_count=self.counter.count(content),
                content_hash=hashlib.sha256(embed_text.encode("utf-8")).hexdigest(),
            )
        )

    # -- one level-1 block
    def add_top(self, top: _Top) -> None:
        # only the heading and an explicit "Policy ID: ..." line: an appendix table also contains IDs
        text_for_id = " ".join([top.title] + [ln.text for ln in top.preamble[:3] if ln.text.lower().startswith("policy id")])
        m = _POLICY_ID.search(text_for_id)
        policy_id = m.group(0) if m else None
        path = f"{top.title} ({policy_id})" if policy_id else top.title

        kind = next(
            (k for k in ("table_row", "glossary", "contacts")
             if _matches(top.title, getattr(self.special, k))),
            None,
        )
        pages = [ln.page for ln in top.lines] or [top.page]

        if kind:  # an appendix: its own chunk type, its content is the level-1 section
            body = "\n".join(ln.text for ln in top.lines)
            idx = self._add_section(parent_index=None, level=1, heading=top.title, section_path=path,
                                    policy_id=policy_id, content=f"{top.title}\n{body}",
                                    page_start=min(pages), page_end=max(pages))
            {"table_row": self._table_chunks, "glossary": self._glossary_chunks,
             "contacts": self._contacts_chunks}[kind](idx, top, path)
            return

        subsections = top.subsections or [(top.title, top.page, top.preamble)]
        outline = "; ".join(h for h, _, _ in top.subsections)
        meta = "\n".join(ln.text for ln in top.preamble)
        top_content = "\n".join(x for x in (top.title, meta, f"Sections: {outline}" if outline else "") if x)
        top_idx = self._add_section(parent_index=None, level=1, heading=top.title, section_path=path,
                                    policy_id=policy_id, content=top_content,
                                    page_start=min(pages), page_end=max(pages))

        units = [
            _Unit(parts=[_Part(h, _atoms_from_lines(lines, self.counter), page)],
                  is_faq=_matches(h, self.special.faq))
            for h, page, lines in subsections
        ]
        for unit in units:
            unit.tokens = self.counter.count(_render_unit(unit))
        for unit in self._merge_small(units):
            self._add_unit(unit, top_idx, path, policy_id)

    def _merge_small(self, units: list[_Unit]) -> list[_Unit]:
        """Small subsections merge with the next one of the SAME policy (never across policies)."""
        cfg, out, i = self.cfg, [], 0
        while i < len(units):
            cur = units[i]
            while (not cur.is_faq and cur.tokens < cfg.min_tokens and i + 1 < len(units)
                   and not units[i + 1].is_faq
                   and cur.tokens + units[i + 1].tokens <= cfg.max_tokens):
                nxt = units[i + 1]
                cur = _Unit(parts=cur.parts + nxt.parts, tokens=cur.tokens + nxt.tokens)
                i += 1
            out.append(cur)
            i += 1
        if (len(out) >= 2 and not out[-1].is_faq and not out[-2].is_faq
                and out[-1].tokens < cfg.min_tokens
                and out[-2].tokens + out[-1].tokens <= cfg.max_tokens):
            last = out.pop()
            prev = out.pop()
            out.append(_Unit(parts=prev.parts + last.parts, tokens=prev.tokens + last.tokens))
        return out

    def _add_unit(self, unit: _Unit, top_idx: int, top_path: str, policy_id: str | None) -> None:
        path = f"{top_path} > {unit.heading}"
        atoms = unit.atoms
        pages = [a.page for a in atoms] + [p.page_start for p in unit.parts]
        content = _render_unit(unit)
        sec_idx = self._add_section(parent_index=top_idx, level=2, heading=unit.heading,
                                    section_path=path, policy_id=policy_id, content=content,
                                    page_start=min(pages), page_end=max(pages))

        if unit.is_faq:
            for atom in atoms:
                if not _FAQ_QUESTION.match(atom.text):
                    continue  # not a Q&A item (e.g. an intro sentence)
                qa = _NUMBERED.sub(r"\2", atom.text, count=1) if _NUMBERED.match(atom.text) else atom.text
                self._add_chunk(sec_idx, "faq", qa, path, unit.heading, policy_id, [atom.page])
            return

        if unit.tokens <= self.cfg.max_tokens:
            self._add_chunk(sec_idx, "text", content, path, unit.heading, policy_id, pages)
            return

        heading = unit.parts[0].heading
        for n, group in enumerate(_pack_atoms(atoms, self.counter, self.cfg)):
            body = _render_atoms(group)
            first_h3 = next((a.h3 for a in group if a.h3), None)
            chunk_path = f"{path} > {first_h3}" if first_h3 else path
            chunk_heading = f"{heading} > {first_h3}" if first_h3 else heading
            self._add_chunk(sec_idx, "text", body, chunk_path, chunk_heading, policy_id,
                            [a.page for a in group])

    # -- appendices
    def _table_chunks(self, sec_idx: int, top: _Top, path: str) -> None:
        _, rows = _table_rows(top.lines)
        groups: list[tuple[str | None, list[tuple[int, str]]]] = []
        for page, cells in rows:
            pid, sentence = _days_sentence(cells)
            if groups and groups[-1][0] == pid and len(groups[-1][1]) < _TABLE_ROWS_PER_CHUNK:
                groups[-1][1].append((page, sentence))
            else:
                groups.append((pid, [(page, sentence)]))
        for pid, items in groups:
            label = items[0][1].split(":", 1)[0] if pid else ""
            chunk_path = f"{path} > {label}" if label else path
            self._add_chunk(sec_idx, "table_row", "\n".join(s for _, s in items), chunk_path,
                            top.title, pid, [p for p, _ in items])

    def _glossary_chunks(self, sec_idx: int, top: _Top, path: str) -> None:
        entries: list[tuple[int, str]] = []
        for line in top.lines:
            if _GLOSSARY_ENTRY.match(line.text) or not entries:
                entries.append((line.page, line.text))
            else:
                entries[-1] = (entries[-1][0], entries[-1][1] + " " + line.text)
        group: list[tuple[int, str]] = []
        for entry in entries + [None]:  # type: ignore[list-item]
            too_big = entry is not None and group and (
                len(group) >= _GLOSSARY_TERMS_PER_CHUNK
                or self.counter.count("\n".join(t for _, t in group + [entry])) > self.cfg.target_tokens
            )
            if entry is None or too_big:
                if group:
                    self._add_chunk(sec_idx, "glossary", "\n".join(t for _, t in group), path,
                                    top.title, None, [p for p, _ in group])
                group = []
            if entry is not None:
                group.append(entry)

    def _contacts_chunks(self, sec_idx: int, top: _Top, path: str) -> None:
        headers, rows = _table_rows(top.lines)
        formatted = []
        for page, cells in rows:
            detail = "; ".join(f"{h}: {v}" for h, v in zip(headers[1:], cells[1:]) if v)
            formatted.append((page, f"{cells[0]} - {detail}"))
        group: list[tuple[int, str]] = []
        for item in formatted + [None]:  # type: ignore[list-item]
            too_big = item is not None and group and (
                self.counter.count("\n".join(t for _, t in group + [item])) > self.cfg.max_tokens
            )
            if item is None or too_big:
                if group:
                    self._add_chunk(sec_idx, "contacts", "\n".join(t for _, t in group), path,
                                    top.title, None, [p for p, _ in group])
                group = []
            if item is not None:
                group.append(item)


def build_chunks(
    lines: list[Line],
    document_title: str,
    cfg: ChunkingConfig | None = None,
    special: SpecialSections | None = None,
) -> ChunkingResult:
    cfg = cfg or ChunkingConfig()
    builder = _Builder(document_title, cfg, special or SpecialSections(), get_counter(cfg.tokenizer))
    for top in _split_tops(lines):
        builder.add_top(top)
    return builder.result

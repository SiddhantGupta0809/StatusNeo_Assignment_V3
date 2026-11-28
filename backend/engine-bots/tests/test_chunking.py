"""Chunking tests use small synthetic pages: no PDF, network or API key needed."""
import re

import pytest

from core.bot_config import ChunkingConfig, SpecialSections
from core.chunking import build_chunks, get_counter
from core.cleaning import clean_pages
from tests.conftest import synthetic_pages

TITLE = "Acme Handbook"
CFG = ChunkingConfig(target_tokens=120, max_tokens=160, min_tokens=40, overlap_tokens=20)


@pytest.fixture(scope="module")
def lines():
    return clean_pages(synthetic_pages())


@pytest.fixture(scope="module")
def result(lines):
    return build_chunks(lines, TITLE, CFG, SpecialSections())


def test_cover_document_control_and_toc_are_dropped(lines):
    text = "\n".join(l.text for l in lines)
    assert "Cover Secret Text" not in text
    assert "Document control body text" not in text
    assert "Table of Contents" not in text
    assert {l.page for l in lines}.isdisjoint({1, 2, 3})


def test_headers_and_footers_are_removed(result, lines):
    everything = "\n".join(l.text for l in lines) + "\n".join(c.embed_text for c in result.chunks)
    assert "Internal – Confidential" not in everything
    assert "Company Internal Policy Handbook" not in everything
    assert "Acme Ltd." not in everything
    assert not re.search(r"Page \d+ of \d+", everything)


def test_no_chunk_crosses_a_policy_boundary(result):
    for chunk in result.chunks:
        if chunk.chunk_type not in ("text", "faq"):
            continue
        section = result.sections[chunk.section_index]
        assert chunk.policy_id == section.policy_id
        policy_no = {"POL-HR-001": "1", "POL-FIN-002": "2"}[chunk.policy_id]
        for clause in re.findall(r"(?m)^(\d+)\.\d+", chunk.content):
            assert clause == policy_no, chunk.content


def test_every_chunk_stays_within_max_tokens(result):
    counter = get_counter(CFG.tokenizer)
    assert result.chunks
    for chunk in result.chunks:
        assert counter.count(chunk.content) <= CFG.max_tokens, chunk.content[:80]


def test_long_subsection_is_split_and_sub_headings_are_kept(result):
    details = [c for c in result.chunks if c.chunk_type == "text" and "Policy Details" in c.section_heading]
    assert len(details) >= 2
    assert any("Sick Leave" in c.section_heading for c in details)
    assert any("Casual Leave" in c.section_heading for c in details)


def test_lost_heading_marker_and_glued_clauses_are_recovered(result):
    carry = [c for c in result.chunks if "Carry Forward" in c.section_heading]
    assert carry, "heading '1.4.3 ... Carry Forward' lost its marker and must still be found"
    text = "\n".join(c.content for c in carry)
    assert "\n1.4.3.2 Ten days may be carried forward." in text


def test_one_chunk_per_faq_pair(result):
    faq = [c for c in result.chunks if c.chunk_type == "faq"]
    assert len(faq) == 2
    assert faq[0].content == "Q: How many sick days?\nA: Twelve days per year."
    assert faq[1].content.startswith("Q: Can I carry leave forward?\nA: Yes")


def test_each_table_row_becomes_a_sentence(result):
    rows = [c for c in result.chunks if c.chunk_type == "table_row"]
    text = "\n".join(c.content for c in rows)
    assert "Leave Policy (POL-HR-001): The maximum time to apply for leave is 7 calendar days." in text
    assert "Leave Policy (POL-HR-001): The time for approval of leave is 1 working day." in text
    assert "Expense Policy (POL-FIN-002): The time to repay a claim is 7 calendar days." in text
    # rows are grouped by policy and never mix two policies in one chunk
    assert len(rows) == 2
    assert all(len({line.split(":")[0] for line in c.content.splitlines()}) == 1 for c in rows)
    assert {c.policy_id for c in rows} == {"POL-HR-001", "POL-FIN-002"}


def test_glossary_and_contacts_have_their_own_chunk_types(result):
    glossary = [c for c in result.chunks if c.chunk_type == "glossary"]
    contacts = [c for c in result.chunks if c.chunk_type == "contacts"]
    assert len(glossary) == 1 and "Leave year: The leave year runs" in glossary[0].content
    assert "Notice period: The notice period" in glossary[0].content
    assert len(contacts) == 1 and "hr@acme.example" in contacts[0].content


def test_small_sections_merge_with_the_next_one_of_the_same_policy(result):
    merged = [s for s in result.sections if s.level == 2 and "Purpose" in s.heading and "Scope" in s.heading]
    assert len(merged) == 1
    chunks = [c for c in result.chunks if c.section_index == merged[0].index]
    assert len(chunks) == 1 and "rest" in chunks[0].content and "all staff" in chunks[0].content
    # the lone Purpose of policy 2 stays alone: merging never crosses into the next policy
    expense = [s for s in result.sections if s.level == 2 and s.policy_id == "POL-FIN-002"]
    assert [s.heading for s in expense] == ["Purpose"]


def test_embed_text_starts_with_the_section_path(result):
    sections = {s.index: s for s in result.sections}
    for chunk in result.chunks:
        if chunk.chunk_type in ("text", "faq"):
            path = sections[chunk.section_index].section_path
            # a chunk under a sub-heading extends the section path ("... > Policy Details > Sick Leave")
            assert chunk.embed_text.startswith(f"{TITLE} > {path}"), chunk.embed_text[:120]
            assert "\n" in chunk.embed_text and chunk.embed_text.split("\n", 1)[0].startswith(f"{TITLE} > {path}")
            assert chunk.content in chunk.embed_text
            assert not chunk.content.startswith(TITLE)  # content stays clean for citations


def test_sections_form_a_tree_and_chunks_point_at_real_sections(result):
    by_index = {s.index: s for s in result.sections}
    for s in result.sections:
        if s.level == 2:
            assert by_index[s.parent_index].level == 1
            assert s.section_path.startswith(by_index[s.parent_index].section_path + " > ")
        else:
            assert s.parent_index is None
    assert {s.policy_id for s in result.sections if s.level == 1 and s.policy_id} == {"POL-HR-001", "POL-FIN-002"}
    assert all(c.section_index in by_index for c in result.chunks)
    assert len({c.content_hash for c in result.chunks}) == len(result.chunks)


def test_a_single_oversized_clause_is_split_within_max_tokens():
    from core.cleaning import Line

    long_clause = "1.1.1 " + " ".join(f"Sentence number {i} says something useful about leave." for i in range(60))
    lines = [Line(1, "1. Big Policy", 2), Line(1, "Policy ID: POL-HR-009", 0),
             Line(1, "1.4 Big Policy – Policy Details and Rules", 4), Line(1, long_clause, 0)]
    out = build_chunks(lines, TITLE, CFG, SpecialSections())
    counter = get_counter(CFG.tokenizer)
    assert len(out.chunks) > 1
    assert all(counter.count(c.content) <= CFG.max_tokens for c in out.chunks)


def test_hyphenated_line_breaks_are_joined():
    from core.parsing import Page

    pages = [Page(1, "cover"), Page(2, "## **1. P**\n\nPolicy ID: POL-HR-001\n\n#### **1.1 P – Purpose**\n\n"
                                       "- **1.1.1** Use multi-\nfactor login at all times.\n")]
    text = "\n".join(l.text for l in clean_pages(pages))
    assert "multifactor login" in text

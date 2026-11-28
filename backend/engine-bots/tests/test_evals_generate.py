"""Test-case generation from the real handbook PDF with a fake LLM (no network)."""
import functools
import re

import pytest

from core.embeddings import ProviderError
from evals.generate import MAX_CASES, generate_cases
from tests.conftest import REAL_BOT_DIR

import evals.generate as _gen

_gen.parse_pdf = functools.lru_cache(maxsize=None)(_gen.parse_pdf)  # parse the 40-page PDF once for all tests

PDF = REAL_BOT_DIR / "data" / "Company_Policy_Handbook_v1.0.pdf"


def fake_llm(fail_every=0):
    calls = {"n": 0}

    def llm(system, user):
        calls["n"] += 1
        if "<titles>" in user:  # the out-of-scope request
            return {"questions": ["What is the stock option vesting schedule?", "Is there free parking for employees?",
                                  "How do I claim relocation assistance?", "What is the dress code on Fridays?"]}
        if fail_every and calls["n"] % fail_every == 0:
            raise TimeoutError("boom")
        words = re.findall(r"\w+", user)[1:9]
        return {"question": "What does the handbook say about " + " ".join(words) + "?", "expected_answer": "See the passage."}

    llm.calls = calls
    return llm


def test_generates_a_mix_of_in_scope_and_out_of_scope_cases():
    out = generate_cases(PDF, "Handbook.pdf", 10, fake_llm())
    assert len(out.cases) == 10 and out.in_scope == 8 and out.out_of_scope == 2
    in_scope = [c for c in out.cases if c["expectedSources"]]
    assert len(in_scope) == 8
    for c in in_scope:
        assert set(c) == {"question", "expectedAnswer", "expectedSources", "expectedContext"} and c["expectedAnswer"]
        assert 40 < len(c["expectedContext"]) <= 4000  # the source passage is saved with the case
        (src,) = c["expectedSources"]
        assert src["document"] == "Handbook.pdf" and 6 <= src["page"] <= 40  # content pages only
    assert len({c["expectedSources"][0]["page"] for c in in_scope}) >= 4  # spread over the document
    oos = [c for c in out.cases if not c["expectedSources"]]
    assert len(oos) == 2 and all("refuse" in c["expectedAnswer"] and "expectedContext" not in c for c in oos)


def test_questions_are_unique():
    out = generate_cases(PDF, "Handbook.pdf", 20, fake_llm())
    qs = [c["question"].lower() for c in out.cases]
    assert len(qs) == len(set(qs))


def test_the_same_pdf_gives_the_same_sample():
    a = generate_cases(PDF, "Handbook.pdf", 8, fake_llm())
    b = generate_cases(PDF, "Handbook.pdf", 8, fake_llm())
    assert [c["question"] for c in a.cases] == [c["question"] for c in b.cases]


def test_some_llm_failures_are_skipped_not_fatal():
    out = generate_cases(PDF, "Handbook.pdf", 10, fake_llm(fail_every=3))
    assert out.in_scope >= 3 and len(out.cases) >= 4


def test_a_skip_reply_is_ignored():
    def llm(system, user):
        if "<titles>" in user:
            return {"questions": ["Is there a gym?"]}
        return {"skip": True}
    out = generate_cases(PDF, "Handbook.pdf", 5, llm)
    assert out.in_scope == 0 and out.out_of_scope == 1


def test_total_failure_raises_a_provider_error():
    def llm(system, user):
        raise TimeoutError("down")
    with pytest.raises(ProviderError):
        generate_cases(PDF, "Handbook.pdf", 6, llm)


def test_count_is_clamped_to_the_maximum():
    out = generate_cases(PDF, "Handbook.pdf", 500, fake_llm())
    assert len(out.cases) <= MAX_CASES


def test_small_counts_have_no_out_of_scope_cases():
    out = generate_cases(PDF, "Handbook.pdf", 3, fake_llm())
    assert out.out_of_scope == 0 and len(out.cases) == 3

"""Prompts are files read at run time; checks compare passage TEXT, so a page shift does not fail a case."""
import uuid
from datetime import datetime

import pytest

from core.settings import Settings
from evals import evaluators as ev
from evals import judge, prompts, runner
from evals.evaluators import BotOutput, CaseInput
from tests.evals_helpers import IN_SCOPE, THRESHOLDS, good_output, judge_all

PASSAGE = ("Casual Leave of 1 to 2 days requires 1 working day of advance notice. Earned Leave of up to 3 working days "
           "requires 5 working days of advance notice and the manager must approve within 2 working days.")


def case(**over):
    base = dict(case_id="c1", question="How much notice for Casual Leave?", expected_answer="1 working day.",
                expected_sources=[{"document": "Handbook.pdf", "page": 14}], expected_context=PASSAGE)
    base.update(over)
    return CaseInput(**base)


def out(**over):
    base = dict(answer="You need 1 working day [1].", citations=[{"document": "Handbook.pdf", "page": 15, "chunkId": 7}],
                retrieved=[{"chunkId": 7, "page": 15, "pageEnd": 15, "similarity": 0.8, "text": PASSAGE}],
                context=[{"n": 1, "chunkId": 7, "document": "Handbook.pdf", "page": 15, "text": PASSAGE}],
                latency_ms=500, bot_url="https://bot.example/ask")
    base.update(over)
    return BotOutput(**base)


# ------------------------------------------------------------------ prompts are files, read at run time
def test_the_prompt_files_exist_and_are_not_empty():
    for name in prompts.NAMES:
        assert len(prompts.load(name)) > 100, name
    assert "Never use page numbers" in prompts.load("judge")


def test_a_prompt_edit_is_used_by_the_next_call_without_a_restart(tmp_path, monkeypatch):
    for name in prompts.NAMES:
        (tmp_path / f"{name}.txt").write_text(f"PROMPT {name} v1", encoding="utf-8")
    monkeypatch.setattr(prompts, "PROMPT_DIR", tmp_path)
    seen = []
    llm = lambda system, user: (seen.append(system), judge_all()(system, user))[1]  # noqa: E731
    ev.evaluate_case(IN_SCOPE, good_output(), THRESHOLDS, llm)
    (tmp_path / "judge.txt").write_text("PROMPT judge v2", encoding="utf-8")  # edited between two calls
    ev.evaluate_case(IN_SCOPE, good_output(), THRESHOLDS, llm)
    assert seen == ["PROMPT judge v1", "PROMPT judge v2"]


def test_missing_or_empty_prompt_files_raise_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "PROMPT_DIR", tmp_path)
    with pytest.raises(prompts.PromptError, match="not found: evals/prompts/judge.txt"):
        prompts.load("judge")
    (tmp_path / "judge.txt").write_text("  \n", encoding="utf-8")
    with pytest.raises(prompts.PromptError, match="empty"):
        prompts.load("judge")


def test_prompt_version_changes_when_a_prompt_changes(tmp_path, monkeypatch):
    for name in prompts.NAMES:
        (tmp_path / f"{name}.txt").write_text("a", encoding="utf-8")
    monkeypatch.setattr(prompts, "PROMPT_DIR", tmp_path)
    v1 = prompts.prompt_version("judge")
    (tmp_path / "judge.txt").write_text("b", encoding="utf-8")
    assert v1 != prompts.prompt_version("judge") and len(v1) == 12


def test_the_judge_receives_the_expected_source_passage():
    llm = judge_all()
    judge.judge_case(llm, "q", "a", "answer", [{"n": 1, "text": "ctx"}], PASSAGE, "SYSTEM")
    assert "<expected_source>\n" + PASSAGE in llm.calls[0]
    llm2 = judge_all()
    judge.judge_case(llm2, "q", "a", "answer", [], "", "SYSTEM")
    assert "(not recorded)" in llm2.calls[0]


def test_a_run_loads_the_judge_prompt_at_start_and_records_its_version(monkeypatch):
    seen = {}
    monkeypatch.setattr(runner.prompts, "load", lambda name: seen.setdefault("loaded", name) and "PROMPT-X")
    monkeypatch.setattr(runner.prompts, "prompt_version", lambda *n: "abc123def456")

    class Pool:  # execute_run never reaches the DB before the backend fails
        def connection(self):
            raise RuntimeError("no db")

    class Backend:
        def run(self, **kw):
            seen["metadata"] = kw["metadata"]
            raise ConnectionError("stop here")

    settings = Settings(OPENAI_API_KEY="k", LANGSMITH_API_KEY="l", _env_file=None)
    runner.execute_run(Pool(), run_id=uuid.uuid4(), bot={"bot_url": "u", "bot_name": "b"},
                       test_set={"name": "s", "version": 1, "checksum": "c" * 10, "cases": [{"id": "1", "question": "q"}]},
                       definitions=[{"check_id": "latency_p95", "label": "L", "comparator": "lte", "threshold": 1, "unit": "ms"}],
                       settings=settings, backend=Backend(), llm=judge_all(), name="RAG_x")
    assert seen["loaded"] == "judge" and seen["metadata"]["judgePromptVersion"] == "abc123def456"


def test_start_run_fails_fast_when_the_judge_prompt_is_missing(monkeypatch):
    from evals import store
    from tests.conftest import FakePool

    def missing(name):
        raise prompts.PromptError(f"Prompt file not found: evals/prompts/{name}.txt")
    monkeypatch.setattr(runner.prompts, "load", missing)
    for bot_type, prompt in (("rag", "judge"), ("conversational", "judge_conversation")):  # each bot type needs ITS prompt
        monkeypatch.setattr(store, "get_bot", lambda conn, bid, t=bot_type: {"bot_id": 1, "bot_name": "b", "bot_url": "u", "bot_type_id": 1, "bot_type": t})
        with pytest.raises(runner.RunRequestError, match=f"evals/prompts/{prompt}.txt") as e:
            runner.start_run(FakePool(), Settings(OPENAI_API_KEY="k", LANGSMITH_API_KEY="l", _env_file=None), "1", str(uuid.uuid4()),
                             backend_factory=lambda s: None, llm_factory=lambda s: None, now=datetime.now)
        assert e.value.status == 500


# ------------------------------------------------------------------ text beats page numbers
def test_containment_measures_how_much_of_the_passage_is_present():
    assert ev.containment(PASSAGE, PASSAGE) == 1.0
    assert ev.containment(PASSAGE, "Something else entirely about parking and canteen timings today") == 0.0
    half = " ".join(PASSAGE.split()[:22])
    assert 0.3 < ev.containment(PASSAGE, half) < 0.8
    assert ev.same_context("", PASSAGE) is False  # no passage recorded: never "same"


def test_the_same_text_on_a_different_page_still_passes_citation_and_recall():
    res = ev.evaluate_case(case(expected_sources=[{"document": "Handbook.pdf", "page": 9}]),
                           out(citations=[{"document": "Handbook.pdf", "page": 15, "chunkId": 7}]), THRESHOLDS, judge_all())
    assert res["citation_accuracy"]["verdict"] == "pass" and "same text" in res["citation_accuracy"]["reason"]
    assert res["retrieval_recall"]["verdict"] == "pass" and "same text" in res["retrieval_recall"]["reason"]


def test_the_next_page_counts_even_without_a_recorded_passage():
    c = case(expected_context="")
    res = ev.evaluate_case(c, out(), THRESHOLDS, judge_all())  # expected p.14, cited p.15
    assert res["citation_accuracy"]["verdict"] == "pass" and "continues across pages" in res["citation_accuracy"]["reason"]
    assert res["retrieval_recall"]["verdict"] == "pass"


def test_two_pages_away_with_different_text_still_fails():
    other = "Reimbursement claims must be submitted within 30 calendar days with original receipts for every expense."
    res = ev.evaluate_case(case(), out(citations=[{"document": "Handbook.pdf", "page": 20, "chunkId": 7}],
                                       retrieved=[{"chunkId": 7, "page": 20, "pageEnd": 20, "similarity": 0.5, "text": other}],
                                       context=[{"n": 1, "chunkId": 7, "document": "Handbook.pdf", "page": 20, "text": other}]),
                           THRESHOLDS, judge_all())
    assert res["citation_accuracy"]["verdict"] == "fail"
    assert res["retrieval_recall"]["verdict"] == "fail" and "expected text" in res["retrieval_recall"]["reason"]


def test_a_retrieved_candidate_can_prove_recall_even_if_the_model_did_not_see_it():
    other = "Totally unrelated reimbursement paragraph about receipts and claims and payment timelines in the finance policy."
    res = ev.evaluate_case(case(), out(context=[{"n": 1, "chunkId": 9, "document": "H.pdf", "page": 30, "text": other}],
                                       retrieved=[{"chunkId": 7, "page": 40, "pageEnd": 40, "similarity": 0.7, "text": PASSAGE}]),
                           THRESHOLDS, judge_all())
    assert res["retrieval_recall"]["verdict"] == "pass"


def test_page_only_cases_keep_working_as_before():
    res = ev.evaluate_case(IN_SCOPE, good_output(), THRESHOLDS, judge_all())
    assert res["citation_accuracy"]["verdict"] == "pass" and res["retrieval_recall"]["verdict"] == "pass"
    far = ev.evaluate_case(IN_SCOPE, good_output(citations=[{"document": "Handbook.pdf", "page": 30}]), THRESHOLDS, judge_all())
    assert far["citation_accuracy"]["verdict"] == "fail"

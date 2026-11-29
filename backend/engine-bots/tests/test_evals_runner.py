"""Run execution with a fake bot, fake judge and an in-process eval backend; the DB layer is captured."""
import uuid
from datetime import datetime

import pytest

from core.settings import Settings
from evals import runner, store
from tests.conftest import FakePool
from tests.evals_helpers import DEFS, FakeResponse, LocalBackend, judge_all

SETTINGS = Settings(OPENAI_API_KEY="sk-test", LANGSMITH_API_KEY="ls-test", JUDGE_MODEL="judge-x", _env_file=None)
SET_ID = uuid.uuid4()


def case(i, q, expected_pages=(14,), answer="12 days per year."):
    return {"id": str(uuid.uuid4()), "origin": "human", "reviewed": True, "botType": "rag", "question": q,
            "expectedAnswer": answer, "expectedSources": [{"document": "Handbook.pdf", "page": p} for p in expected_pages]}


CASES = [case(1, "q good"), case(2, "q wrong number"), case(3, "q out of scope", ()), case(4, "q bot down")]


def bot_post(url, json, timeout):
    assert json["includeContext"] is True and json["history"] == []
    q = json["message"]
    if q == "q bot down":
        return FakeResponse(502, {"detail": "upstream failed"})
    if q == "q out of scope":
        return FakeResponse(200, {"content": "I couldn't find this.", "refused": True, "citations": [], "retrieved": [], "context": []})
    return FakeResponse(200, {
        "content": "You get 12 days [1].", "refused": False, "citations": [{"document": "Handbook.pdf", "page": 14, "policyId": "POL-HR-003"}],
        "retrieved": [{"chunkId": 5, "page": 14, "pageEnd": 14, "similarity": 0.8}],
        "context": [{"n": 1, "document": "Handbook.pdf", "page": 14, "text": "Sick leave is 12 days."}],
    })


@pytest.fixture
def db(monkeypatch):
    saved = {"progress": [], "results": None, "finished": None, "failed": None, "runs": []}
    bot = {"bot_id": 1, "bot_name": "HR Policy Bot", "bot_url": "https://bot.example/rag/x/ask", "bot_type_id": 1, "bot_type": "rag"}
    ts = {"test_set_id": SET_ID, "name": "HR set", "version": 2, "status": "published", "checksum": "abcdef1234567890",
          "bot_type_id": 1, "bot_type": "rag", "cases": CASES}
    state = {"bot": bot, "ts": ts}
    monkeypatch.setattr(store, "get_bot", lambda conn, bid: state["bot"] if bid == 1 else None)
    monkeypatch.setattr(store, "get_test_set", lambda conn, sid: state["ts"] if sid == SET_ID else None)
    monkeypatch.setattr(store, "get_check_definitions", lambda conn, tid: DEFS)
    monkeypatch.setattr(store, "run_name_exists", lambda conn, name: name in saved["runs"])
    def create_run(conn, **kw):
        saved["runs"].append(kw["name"]); saved["created"] = kw
        return uuid.uuid4()
    monkeypatch.setattr(store, "create_run", create_run)
    monkeypatch.setattr(store, "update_progress", lambda conn, rid, n: saved["progress"].append(n))
    monkeypatch.setattr(store, "save_case_results", lambda conn, rid, res: saved.update(results=res))
    monkeypatch.setattr(store, "finish_run", lambda conn, rid, agg, **kw: saved.update(finished=(agg, kw)))
    monkeypatch.setattr(store, "fail_run", lambda conn, rid, err: saved.update(failed=err))
    return saved, state


def start(db, bot_id="1", test_set_id=str(SET_ID), settings=SETTINGS, backend=None, llm=None, **kw):
    backend = backend or LocalBackend()
    llm = llm or judge_all()
    return runner.start_run(FakePool(), settings, bot_id, test_set_id, backend_factory=lambda s: backend,
                            llm_factory=lambda s: llm, post=bot_post, background=False,
                            now=lambda: datetime(2026, 11, 28, 14, 30, 5), **kw), backend


def test_a_full_run_is_scored_aggregated_and_saved(db):
    saved, _ = db
    judge = judge_all(answer_correctness="pass")
    (run_id, name), backend = start(db, llm=judge)
    assert name == "RAG_HRPolicyBot_20261128_143005"
    assert saved["failed"] is None
    agg, kw = saved["finished"]
    assert kw["experiment_url"] == "https://smith.example/experiment/1"
    call = backend.calls[0]
    assert call["dataset"] == "HR set-v2-abcdef12" and call["n"] == 4 and call["prefix"] == name
    assert call["evaluators"] == [d["check_id"] for d in DEFS]
    assert call["metadata"]["judgeModel"] == "judge-x"

    results = {r["testCase"]["question"]: r for r in saved["results"]}
    good = {c["checkId"]: c["verdict"] for c in results["q good"]["checks"]}
    assert set(good.values()) == {"pass"}
    oos = {c["checkId"]: c["verdict"] for c in results["q out of scope"]["checks"]}
    assert oos["refusal_correctness"] == "pass" and oos["answer_relevance"] == "not_applicable"
    down = {c["checkId"]: c["verdict"] for c in results["q bot down"]["checks"]}
    assert set(down.values()) == {"error"}
    assert results["q bot down"]["actual"]["error"].startswith("HTTP 502")

    # ERROR counts as FAIL, so the run is not certified, and N/A is excluded from rates
    assert agg["outcome"] == "not_certified" and agg["exitCode"] == 1
    faith = next(c for c in agg["checks"] if c["checkId"] == "faithfulness")
    assert faith["counts"] == {"pass": 2, "fail": 0, "error": 1, "notApplicable": 1}
    assert faith["actual"] == round(2 / 3, 3)
    assert agg["totals"]["error"] == 7  # every check of the failed case
    assert agg["latency"]["p50"] >= 0 and set(agg["latency"]) == {"p50", "p95"}  # latency is reported, not judged
    assert "latency_p95" not in [c["checkId"] for c in agg["checks"]]

    actual = results["q good"]["actual"]
    assert actual["botType"] == "rag" and actual["answer"] == "You get 12 days [1]."
    assert actual["citations"][0]["page"] == 14 and actual["retrievedChunks"][0]["text"] == "Sick leave is 12 days."
    assert results["q good"]["testCase"]["question"] == "q good"  # a snapshot of the case as run


def test_the_judge_runs_once_per_answered_case(db):
    judge = judge_all()
    start(db, llm=judge)
    assert len(judge.calls) == 2  # "q good" and "q wrong number"; the refusal and the failed call need no judge


def test_progress_is_reported_per_case(db):
    saved, _ = db
    start(db)
    assert sorted(saved["progress"]) == [1, 2, 3, 4]


def test_judge_verdicts_flow_into_the_results(db):
    saved, _ = db
    start(db, llm=judge_all(answer_correctness="fail"))
    agg, _ = saved["finished"]
    corr = next(c for c in agg["checks"] if c["checkId"] == "answer_correctness")
    assert corr["counts"]["fail"] == 2 and corr["status"] == "fail"


def test_a_backend_crash_marks_the_run_failed(db):
    saved, _ = db

    class Boom:
        def run(self, **kw):
            raise ConnectionError("LangSmith is unreachable")

    start(db, backend=Boom())
    assert saved["finished"] is None and "ConnectionError" in saved["failed"]


def test_run_names_stay_unique(db):
    (_, first), _ = start(db)
    (_, second), _ = start(db)
    assert first == "RAG_HRPolicyBot_20261128_143005" and second == first + "_2"


@pytest.mark.parametrize("kwargs, status, text", [
    ({"bot_id": "99"}, 404, "Bot not found"),
    ({"bot_id": "abc"}, 404, "Bot not found"),
    ({"test_set_id": str(uuid.uuid4())}, 404, "Test set not found"),
    ({"test_set_id": "nope"}, 404, "Test set not found"),
])
def test_unknown_ids_are_404(db, kwargs, status, text):
    with pytest.raises(runner.RunRequestError) as e:
        start(db, **kwargs)
    assert e.value.status == status and text in e.value.message


def test_start_validation_rules(db):
    saved, state = db
    state["ts"]["status"] = "draft"
    with pytest.raises(runner.RunRequestError, match="published") as e:
        start(db)
    assert e.value.status == 409
    state["ts"]["status"] = "published"

    state["bot"]["bot_type"] = "agent"
    with pytest.raises(runner.RunRequestError, match="Only RAG, conversational and classifier") as e:
        start(db)
    assert e.value.status == 400
    state["bot"]["bot_type"] = "rag"

    state["bot"]["bot_url"] = None
    with pytest.raises(runner.RunRequestError, match="no endpoint URL") as e:
        start(db)
    assert e.value.status == 400
    state["bot"]["bot_url"] = "https://bot.example/ask"

    state["ts"]["bot_type"] = "conversational"
    with pytest.raises(runner.RunRequestError, match="own type"):
        start(db)
    state["ts"]["bot_type"] = "rag"

    state["ts"]["cases"] = []
    with pytest.raises(runner.RunRequestError, match="no cases"):
        start(db)
    assert saved["runs"] == []  # nothing was created by any rejected request


def test_missing_keys_reject_the_run_up_front(db):
    saved, _ = db
    no_ls = Settings(OPENAI_API_KEY="sk", _env_file=None)
    with pytest.raises(runner.RunRequestError, match="LANGSMITH_API_KEY") as e:
        start(db, settings=no_ls)
    assert e.value.status == 503
    with pytest.raises(runner.RunRequestError, match="OPENAI_API_KEY"):
        start(db, settings=Settings(LANGSMITH_API_KEY="ls", _env_file=None))
    assert saved["runs"] == []


def test_call_bot_turns_every_failure_into_an_error_value():
    def boom(url, json, timeout):
        raise TimeoutError("slow")
    out = runner.call_bot("https://bot.example/ask", "q", boom)
    assert out.error.startswith("TimeoutError") and out.latency_ms >= 0
    assert runner.call_bot("https://bot.example/ask", "q", lambda u, json, timeout: FakeResponse(500, {"detail": "x"})).error == "HTTP 500 x"
    class BadJson(FakeResponse):
        def json(self):
            raise ValueError("not json")
    assert "ValueError" in runner.call_bot("https://bot.example/ask", "q", lambda u, json, timeout: BadJson(200)).error


def test_start_run_ignores_a_latency_check_still_listed_in_an_older_database(db, monkeypatch):
    legacy = DEFS + [{"check_id": "latency_p95", "label": "Latency p95", "description": "d", "comparator": "lte", "threshold": 1, "unit": "ms"}]
    monkeypatch.setattr(store, "get_check_definitions", lambda conn, tid: legacy)
    saved, _ = db
    (_, _), backend = start(db)
    assert "latency_p95" not in backend.calls[0]["evaluators"]
    assert "latency_p95" not in [c["checkId"] for c in saved["finished"][0]["checks"]]

"""Retrieval metrics through the real RAG runner (bot, judge and eval backend are fakes)."""
from evals import runner, store
from tests.evals_helpers import DEFS, FakeResponse
from tests.test_evals_runner import CASES, bot_post, db, start  # noqa: F401  (db is a fixture)

METRIC_DEFS = [
    {"check_id": "context_precision", "label": "Context precision@6", "description": "d", "comparator": "gte", "threshold": 0.6, "unit": "ratio"},
    {"check_id": "context_recall", "label": "Context recall@6", "description": "d", "comparator": "gte", "threshold": 0.8, "unit": "ratio"},
    {"check_id": "mrr", "label": "MRR", "description": "d", "comparator": "gte", "threshold": 0.7, "unit": "ratio"},
]


class Capturing:
    """An in-process eval backend that also keeps what every evaluator returned (what LangSmith would receive)."""

    def __init__(self):
        self.returned: dict[str, list[dict]] = {}

    def run(self, *, dataset_name, examples, target, evaluators, experiment_prefix, max_concurrency, metadata):
        for ex in examples:
            out = target(ex["inputs"])
            for e in evaluators:
                self.returned.setdefault(e.__name__, []).append(e(ex["inputs"], out))
        return None


def test_metrics_are_scored_aggregated_and_stored_through_the_runner(db, monkeypatch):
    saved, _ = db
    monkeypatch.setattr(store, "get_check_definitions", lambda conn, tid: DEFS + METRIC_DEFS)
    backend = Capturing()
    start(db, backend=backend)
    assert saved["failed"] is None
    agg, _ = saved["finished"]
    by_id = {c["checkId"]: c for c in agg["checks"]}
    # 2 answerable cases retrieved their page at rank 1; the unanswerable one is N/A; the failed bot call is an ERROR (score 0)
    for c in ("context_precision", "context_recall", "mrr"):
        assert by_id[c]["counts"] == {"pass": 2, "fail": 0, "error": 1, "notApplicable": 1}, c
        assert by_id[c]["actual"] == round(2 / 3, 3), c  # the mean (1 + 1 + 0) / 3
    assert [by_id[c]["status"] for c in ("context_precision", "context_recall", "mrr")] == ["pass", "fail", "fail"]  # vs 0.60 / 0.80 / 0.70
    # LangSmith gets the metric's own score (not 0/1), and nothing for a not-applicable case
    scores = [r["score"] for r in backend.returned["mrr"]]
    assert scores.count(1.0) == 2 and scores.count(0) == 1 and scores.count(None) == 1
    assert backend.returned["mrr"][0]["key"] == "mrr" and backend.returned["faithfulness"][0]["score"] in (0, 1)


def test_every_rag_case_stores_its_ranking_for_audit(db, monkeypatch):
    saved, _ = db
    monkeypatch.setattr(store, "get_check_definitions", lambda conn, tid: DEFS + METRIC_DEFS)
    start(db)
    results = {r["testCase"]["question"]: r for r in saved["results"]}
    good = results["q good"]["actual"]["retrieval"]
    assert good["k"] == 6 and good["items"] == [{"rank": 1, "chunkId": 5, "page": 14, "pageEnd": 14, "similarity": 0.8, "sectionPath": None,
                                                 "relevant": True, "sentToModel": False}]
    assert results["q out of scope"]["actual"]["retrieval"]["items"] == []  # nothing retrieved; relevance unknown for unanswerable cases
    assert "retrieval" not in results["q bot down"]["actual"]  # the bot never answered
    check = next(c for c in results["q good"]["checks"] if c["checkId"] == "mrr")
    assert check["score"] == 1.0 and check["evidence"]["label"] == "Retrieved chunks (top 6)"


def test_an_empty_retrieved_list_is_retrieval_that_found_nothing_but_a_missing_field_is_unknown():
    with_list = runner.call_bot("u", "q", lambda u, json, timeout: FakeResponse(200, {"content": "a", "retrieved": []}))
    without = runner.call_bot("u", "q", lambda u, json, timeout: FakeResponse(200, {"content": "a"}))
    assert with_list.has_retrieval is True and without.has_retrieval is False
    assert runner.BotOutput.from_dict(with_list.to_dict()).has_retrieval is True


def test_runs_defined_without_the_metrics_behave_exactly_as_before(db):
    saved, _ = db
    start(db)
    agg, _ = saved["finished"]
    assert [c["checkId"] for c in agg["checks"]] == [d["check_id"] for d in DEFS]
    assert all("score" not in c for r in saved["results"] for c in r["checks"])

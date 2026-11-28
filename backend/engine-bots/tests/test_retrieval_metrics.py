"""Context precision@k, context recall and MRR: the maths, the relevance rule, the checks and the aggregation."""
import pytest

from evals import aggregate
from evals import evaluators as ev
from evals import retrieval_metrics as rm
from evals.evaluators import BotOutput, CaseInput
from tests.evals_helpers import DEFS, THRESHOLDS, good_output, judge_all

PASSAGE = ("Casual Leave of 1 to 2 days requires 1 working day of advance notice. Earned Leave of up to 3 working days requires 5 working days "
           "of advance notice and the manager must approve within 2 working days of the request being submitted in the portal.")
WORDS = PASSAGE.split()
FIRST_HALF, SECOND_HALF = " ".join(WORDS[:len(WORDS) // 2]), " ".join(WORDS[len(WORDS) // 2:])
UNRELATED = "Reimbursement claims must be submitted within 30 calendar days with original receipts for every expense that is claimed from the company."
METRICS = {c: {"check_id": c, "comparator": "gte", "threshold": t} for c, t in (("context_precision", 0.6), ("context_recall", 0.8), ("mrr", 0.7))}
TH = {**THRESHOLDS, **METRICS}


def case(passage=PASSAGE, pages=(14,), **kw):
    return CaseInput("c1", "How much notice for Casual Leave?", "1 working day.", [{"document": "H.pdf", "page": p} for p in pages], passage, **kw)


def chunk(text, page=14, end=None, cid=1, sim=0.8, section="Leave"):
    return {"chunkId": cid, "page": page, "pageEnd": end or page, "similarity": sim, "sectionPath": section, "text": text}


# ------------------------------------------------------------------ the maths (golden examples)
@pytest.mark.parametrize("flags, expected", [
    ([False, True, False, True], 0.5),        # (1/2 + 2/4) / 2
    ([True, False, False, False], 1.0),       # a relevant chunk first
    ([False, False, True, False], 1 / 3),     # the same chunk at rank 3
    ([True, True, True, True, True, True], 1.0),
    ([False] * 6, 0.0),
    ([False] * 6 + [True], 0.0),              # a hit beyond k does not count
    ([], 0.0),
])
def test_rank_weighted_precision_at_k(flags, expected):
    assert rm.precision_at_k(flags) == pytest.approx(expected)


def test_precision_rewards_ranking_the_relevant_chunk_first():
    assert rm.precision_at_k([True, False, False]) > rm.precision_at_k([False, True, False]) > rm.precision_at_k([False, False, True])


@pytest.mark.parametrize("flags, rank, rr", [([True], 1, 1.0), ([False, False, True], 3, 1 / 3), ([False] * 7 + [True], 8, 0.125), ([False] * 4, None, 0.0), ([], None, 0.0)])
def test_reciprocal_rank_looks_at_every_candidate(flags, rank, rr):
    assert rm.first_relevant_rank(flags) == rank and rm.reciprocal_rank(flags) == pytest.approx(rr)


# ------------------------------------------------------------------ what counts as a relevant chunk
def test_a_chunk_with_the_passage_is_relevant_and_unrelated_text_is_not():
    flags = rm.relevance_flags(case(), [chunk(UNRELATED), chunk(PASSAGE), chunk("Intro text. " + PASSAGE + " More text after it follows here.")])
    assert flags == [False, True, True]


def test_a_chunk_mostly_inside_the_passage_is_relevant_even_if_it_holds_only_part_of_it():
    assert rm.relevance_flags(case(), [chunk(FIRST_HALF)]) == [True]


def test_a_neighbour_that_only_shares_the_overlap_is_not_relevant():
    neighbour = " ".join(WORDS[-8:]) + " " + UNRELATED  # the 8-word overlap of a neighbouring chunk, then other content
    assert rm.relevance_flags(case(), [chunk(neighbour)]) == [False]


def test_a_passage_split_over_two_chunks_makes_both_relevant():
    assert rm.relevance_flags(case(), [chunk(FIRST_HALF, cid=1), chunk(SECOND_HALF, page=15, cid=2)]) == [True, True]


def test_without_a_passage_the_page_range_decides():
    c = case(passage="", pages=(14,))
    assert rm.relevance_flags(c, [chunk("x", 13, 14), chunk("x", 15), chunk("x", 14), {"chunkId": 9, "text": "x"}]) == [True, False, True, False]


# ------------------------------------------------------------------ recall
def test_context_recall_is_graded():
    assert rm.context_recall(case(), [chunk(PASSAGE)]) == pytest.approx(1.0)
    assert rm.context_recall(case(), [chunk(UNRELATED)]) == 0.0
    half = rm.context_recall(case(), [chunk(FIRST_HALF)])
    assert 0.3 < half < 0.7
    assert rm.context_recall(case(), [chunk(FIRST_HALF), chunk(SECOND_HALF)]) > 0.9  # the two halves together cover it


def test_recall_only_counts_the_top_k_chunks():
    ranked = [chunk(UNRELATED, cid=i) for i in range(6)] + [chunk(PASSAGE, cid=99)]
    assert rm.context_recall(case(), ranked) == 0.0


def test_recall_without_a_passage_is_the_share_of_expected_pages_covered():
    c = case(passage="", pages=(14, 20))
    assert rm.context_recall(c, [chunk("x", 14)]) == 0.5 and rm.context_recall(c, [chunk("x", 14), chunk("y", 19, 20)]) == 1.0
    assert rm.context_recall(case(passage="", pages=()), [chunk("x")]) is None


# ------------------------------------------------------------------ the checks
def run(c, out):
    return ev.evaluate_case(c, out, TH, judge_all())


def retrieval_out(*chunks, has=True, **kw):
    return good_output(retrieved=list(chunks), has_retrieval=has, **kw)


def test_a_good_ranking_passes_all_three_with_scores():
    res = run(case(), retrieval_out(chunk(PASSAGE, cid=1), chunk(UNRELATED, cid=2)))
    for c in ("context_precision", "context_recall", "mrr"):
        assert res[c]["verdict"] == "pass" and res[c]["score"] == 1.0, c
    assert "rank 1" in res["context_precision"]["reason"] and res["mrr"]["reason"].startswith("First relevant chunk at rank 1 of 2")
    ev_ = res["mrr"]["evidence"]
    assert ev_["label"] == "Retrieved chunks (top 6)" and ev_["kind"] == "retrieved_chunk" and "#1" in ev_["text"] and "RELEVANT" in ev_["text"]


def test_the_relevant_chunk_ranked_third_fails_precision_and_mrr_but_not_recall():
    res = run(case(), retrieval_out(chunk(UNRELATED, cid=1), chunk(UNRELATED, cid=2), chunk(PASSAGE, cid=3)))
    assert res["context_precision"]["verdict"] == "fail" and res["context_precision"]["score"] == pytest.approx(0.333, abs=1e-3)
    assert res["mrr"]["verdict"] == "fail" and res["mrr"]["score"] == pytest.approx(0.333, abs=1e-3) and "below the 0.70 threshold" in res["mrr"]["reason"]
    assert res["context_recall"]["verdict"] == "pass"


def test_nothing_relevant_scores_zero_everywhere():
    res = run(case(), retrieval_out(*[chunk(UNRELATED, cid=i) for i in range(1, 5)]))
    assert {res[c]["score"] for c in ("context_precision", "context_recall", "mrr")} == {0.0}
    assert "No relevant chunk in the top 6 of 4" in res["context_precision"]["reason"] and "No relevant chunk among the 4" in res["mrr"]["reason"]


def test_a_hit_beyond_k_counts_for_mrr_only():
    res = run(case(), retrieval_out(*[chunk(UNRELATED, cid=i) for i in range(1, 8)], chunk(PASSAGE, cid=8)))
    assert res["context_precision"]["score"] == 0.0 and res["context_recall"]["score"] == 0.0 and res["mrr"]["score"] == 0.125


def test_unanswerable_questions_and_black_box_bots_are_not_applicable():
    out_of_scope = CaseInput("c2", "Stock plan?", "refuse", [], "")
    res = run(out_of_scope, retrieval_out(chunk(UNRELATED), refused=True, answer="I couldn't find this."))
    assert {res[c]["verdict"] for c in METRICS} == {"not_applicable"} and "unanswerable" in res["mrr"]["reason"]
    black_box = run(case(), retrieval_out(has=False))
    assert {black_box[c]["verdict"] for c in METRICS} == {"not_applicable"} and "does not return its retrieved chunks" in black_box["mrr"]["reason"]


def test_a_bot_that_retrieved_nothing_scores_zero_but_a_missing_field_is_not_applicable():
    assert {run(case(), retrieval_out(has=True))[c]["score"] for c in METRICS} == {0.0}


def test_a_failed_bot_call_is_an_error_for_all_three():
    res = run(case(), BotOutput(error="HTTP 502", latency_ms=1, bot_url="u"))
    assert {res[c]["verdict"] for c in METRICS} == {"error"}


def test_retrieval_is_scored_even_when_the_bot_then_refused():
    res = run(case(), retrieval_out(chunk(PASSAGE), refused=True, answer="I couldn't find this.", citations=[]))
    assert res["mrr"]["verdict"] == "pass" and res["refusal_correctness"]["verdict"] == "fail"  # retrieval fine, generation refused


def test_the_checks_only_appear_when_they_are_configured():
    assert not set(METRICS) & set(ev.evaluate_case(case(), retrieval_out(chunk(PASSAGE)), THRESHOLDS, judge_all()))


# ------------------------------------------------------------------ aggregation
def cc(check_id, verdict, score=None):
    return {"checkId": check_id, "verdict": verdict, **({"score": score} if score is not None else {})}


def agg_for(rows):
    defs = DEFS + [{**METRICS["mrr"], "label": "MRR", "unit": "ratio", "description": "d"}]
    cases = [{"latencyMs": 100, "checks": [cc(d["check_id"], "pass") for d in DEFS] + [row]} for row in rows]
    return aggregate.aggregate_run(defs, cases)


def test_the_run_value_is_the_mean_of_the_scores_with_not_applicable_left_out_and_errors_as_zero():
    agg = agg_for([cc("mrr", "pass", 1.0), cc("mrr", "fail", 0.5), cc("mrr", "not_applicable"), cc("mrr", "error")])
    mrr = next(c for c in agg["checks"] if c["checkId"] == "mrr")
    assert mrr["actual"] == 0.5 and mrr["counts"] == {"pass": 1, "fail": 1, "error": 1, "notApplicable": 1}  # (1 + 0.5 + 0) / 3
    assert mrr["status"] == "fail" and agg["outcome"] == "not_certified"


def test_the_mean_decides_the_status_not_the_pass_rate():
    agg = agg_for([cc("mrr", "pass", 0.9), cc("mrr", "pass", 0.8), cc("mrr", "fail", 0.6)])
    mrr = next(c for c in agg["checks"] if c["checkId"] == "mrr")
    assert mrr["actual"] == pytest.approx(0.767, abs=1e-3) and mrr["status"] == "pass"


def test_no_applicable_case_means_not_applicable_never_zero():
    mrr = next(c for c in agg_for([cc("mrr", "not_applicable")])["checks"] if c["checkId"] == "mrr")
    assert mrr["actual"] is None and mrr["status"] == "not_applicable"


def test_other_checks_keep_the_pass_rate_rule_and_latency_stays_informational():
    agg = agg_for([cc("mrr", "pass", 1.0)])
    assert next(c for c in agg["checks"] if c["checkId"] == "faithfulness")["actual"] == 1.0
    assert "latency_p95" not in [c["checkId"] for c in agg["checks"]] and set(agg["latency"]) == {"p50", "p95"}


def test_the_stored_ranking_marks_relevance_and_what_reached_the_model():
    rec = rm.retrieval_record([chunk(PASSAGE, cid=1), chunk(UNRELATED, cid=2)], [True, False], [{"chunkId": 1, "text": "ctx"}])
    assert rec["k"] == 6 and [(i["rank"], i["relevant"], i["sentToModel"]) for i in rec["items"]] == [(1, True, True), (2, False, False)]
    assert rm.retrieval_record([chunk(PASSAGE)], None, [])["items"][0]["relevant"] is None  # unanswerable: relevance unknown

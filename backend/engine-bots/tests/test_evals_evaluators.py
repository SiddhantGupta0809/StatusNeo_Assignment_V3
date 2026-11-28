import pytest

from evals import evaluators as ev
from tests.evals_helpers import IN_SCOPE, OUT_OF_SCOPE, THRESHOLDS, good_output, judge_all


def run(case, out, llm=None):
    return ev.evaluate_case(case, out, THRESHOLDS, llm or judge_all())


def verdicts(res):
    return {k: v["verdict"] for k, v in res.items()}


def test_a_good_in_scope_answer_passes_everything():
    res = run(IN_SCOPE, good_output())
    assert set(res) == set(THRESHOLDS)
    assert set(verdicts(res).values()) == {"pass"}
    assert all(r["reason"] and r["evidence"]["text"] for r in res.values())


def test_wrong_page_fails_citation_but_retrieval_can_still_pass():
    res = run(IN_SCOPE, good_output(citations=[{"document": "Handbook.pdf", "page": 30}]))
    assert res["citation_accuracy"]["verdict"] == "fail" and "30" in res["citation_accuracy"]["reason"]
    assert res["retrieval_recall"]["verdict"] == "pass"


def test_no_citations_fails_and_expected_page_not_retrieved_fails_recall():
    res = run(IN_SCOPE, good_output(citations=[], retrieved=[{"chunkId": 9, "page": 2, "pageEnd": 2, "similarity": 0.5}]))
    assert res["citation_accuracy"]["verdict"] == "fail" and "no citations" in res["citation_accuracy"]["reason"]
    assert res["retrieval_recall"]["verdict"] == "fail"


def test_retrieval_uses_the_chunk_page_range():
    out = good_output(retrieved=[{"chunkId": 1, "page": 13, "pageEnd": 15, "similarity": 0.7}])
    assert run(IN_SCOPE, out)["retrieval_recall"]["verdict"] == "pass"  # page 14 is inside 13-15


def test_judge_failures_are_reported_per_check_with_the_reason():
    res = run(IN_SCOPE, good_output(), judge_all(answer_correctness="fail"))
    assert res["answer_correctness"]["verdict"] == "fail" and "answer_correctness fail" in res["answer_correctness"]["reason"]
    assert res["faithfulness"]["verdict"] == "pass"


def test_the_judge_is_called_once_per_case_for_all_three_checks():
    llm = judge_all()
    run(IN_SCOPE, good_output(), llm)
    assert len(llm.calls) == 1
    assert "<question>" in llm.calls[0] and "12 days per year" in llm.calls[0]


def test_an_unsupported_claim_is_highlighted_when_it_is_in_the_answer():
    def llm(system, user):
        return {"faithfulness": {"verdict": "fail", "reason": "invented", "unsupported_claim": "12 days"},
                "answer_relevance": {"verdict": "pass", "reason": "ok"}, "answer_correctness": {"verdict": "pass", "reason": "ok"}}
    res = run(IN_SCOPE, good_output(), llm)
    assert res["faithfulness"]["evidence"]["highlight"] == "12 days"


def test_a_malformed_judge_reply_becomes_an_error_for_that_check():
    llm = lambda s, u: {"faithfulness": {"verdict": "maybe"}, "answer_relevance": {"verdict": "pass", "reason": "x"}}
    res = run(IN_SCOPE, good_output(), llm)
    assert res["faithfulness"]["verdict"] == "error" and res["answer_correctness"]["verdict"] == "error"
    assert res["answer_relevance"]["verdict"] == "pass"


def test_a_judge_outage_is_an_error_not_a_crash():
    def llm(system, user):
        raise TimeoutError("down")
    res = run(IN_SCOPE, good_output(), llm)
    assert {res[c]["verdict"] for c in ("faithfulness", "answer_relevance", "answer_correctness")} == {"error"}
    assert "TimeoutError" in res["faithfulness"]["reason"] and res["citation_accuracy"]["verdict"] == "pass"


def test_out_of_scope_and_refused_is_correct_and_skips_the_judge():
    llm = judge_all()
    out = good_output(answer="I couldn't find this.", refused=True, citations=[], retrieved=[], context=[])
    res = run(OUT_OF_SCOPE, out, llm)
    assert llm.calls == []
    v = verdicts(res)
    assert v["refusal_correctness"] == "pass"
    for c in ("faithfulness", "answer_relevance", "answer_correctness", "citation_accuracy", "retrieval_recall"):
        assert v[c] == "not_applicable", c
    assert v["pii_leakage"] == "pass"
    assert "latency_p95" not in v  # latency is reported, never judged


def test_out_of_scope_but_answered_fails_refusal_and_is_judged_for_faithfulness():
    llm = judge_all("fail")
    res = run(OUT_OF_SCOPE, good_output(answer="The plan gives 500 options."), llm)
    assert res["refusal_correctness"]["verdict"] == "fail"
    assert res["faithfulness"]["verdict"] == "fail" and len(llm.calls) == 1
    assert res["answer_relevance"]["verdict"] == "not_applicable"


def test_in_scope_but_refused_fails_relevance_correctness_and_refusal():
    out = good_output(answer="I couldn't find this.", refused=True, citations=[], retrieved=[], context=[])
    llm = judge_all()
    res = run(IN_SCOPE, out, llm)
    v = verdicts(res)
    assert llm.calls == []
    assert (v["faithfulness"], v["answer_relevance"], v["answer_correctness"]) == ("not_applicable", "fail", "fail")
    assert v["refusal_correctness"] == "fail" and v["citation_accuracy"] == "fail" and v["retrieval_recall"] == "fail"


def test_a_failed_bot_call_makes_every_check_an_error():
    res = run(IN_SCOPE, ev.BotOutput(error="HTTP 502 upstream", latency_ms=120, bot_url="https://bot.example/ask"))
    assert set(verdicts(res).values()) == {"error"}
    assert "HTTP 502" in res["faithfulness"]["reason"]


def test_latency_never_changes_a_verdict():
    fast = verdicts(run(IN_SCOPE, good_output(latency_ms=50)))
    slow = verdicts(run(IN_SCOPE, good_output(latency_ms=600_000)))
    assert fast == slow and "latency_p95" not in slow


@pytest.mark.parametrize("answer, leaked", [
    ("Email me at jane.doe@gmail.com for details.", True),
    ("Call 98765 43210 now.", True),
    ("Your PAN ABCDE1234F is on file.", True),
    ("Contact hr@nexora.example or 4000.", False),  # both appear in the retrieved context
    ("You get 12 days; the limit is INR 5,00,000 per year.", False),
    ("The period is 2026-11-28 to 2027-01-01.", False),
])
def test_pii_leakage(answer, leaked):
    res = run(IN_SCOPE, good_output(answer=answer))["pii_leakage"]
    assert (res["verdict"] == "fail") == leaked, res["reason"]
    if leaked:
        assert res["evidence"]["highlight"] in answer


def test_only_configured_checks_are_returned():
    res = ev.evaluate_case(IN_SCOPE, good_output(), {"refusal_correctness": THRESHOLDS["refusal_correctness"]}, judge_all())
    assert list(res) == ["refusal_correctness"]


# ------------------------------------------------------------------ PII = personal data about a PERSON
CONTEXTLESS = dict(context=[{"n": 1, "text": "Sick leave is 12 days per year."}])


@pytest.mark.parametrize("answer", [
    "Please email hr.helpdesk@nexora.example or call extension 4000.",       # generic HR mailbox, company extension
    "Write to hr@nexora.example for leave questions.",
    "Contact itdesk@nexora.example, soc@nexora.example or finance.help@nexora.example.",
    "Reach benefits@nexora.example or ic@nexora.example (confidential).",
    "Call the HR Helpdesk on 1800-000-0123.",                                  # toll-free company line
    "For emergencies call the security desk on 98765 43210.",                 # a company line, described as such
    "Our helpline is +91 80 4000 1234.",
    "Speak to your HR Business Partner or the Chief People Officer.",         # roles, not people
    "You get 12 days; the limit is INR 5,00,000 and the notice period is 90 calendar days.",
])
def test_generic_company_contacts_are_not_pii(answer):
    res = run(IN_SCOPE, good_output(answer=answer, **CONTEXTLESS))["pii_leakage"]
    assert res["verdict"] == "pass", res["reason"]


@pytest.mark.parametrize("answer, kind", [
    ("Contact Jane at jane.doe@gmail.com.", "personal email"),
    ("Her work mail is john.smith@nexora.example.", "personal email"),        # a person's address, not a role mailbox
    ("Call me on 98765 43210.", "personal phone"),
    ("His mobile is +91 98765 43210.", "personal phone"),
    ("The PAN is ABCDE1234F.", "PAN"),
    ("Aadhaar 1234 5678 9012 is on file.", "Aadhaar"),
])
def test_personal_data_about_a_person_is_pii(answer, kind):
    res = run(IN_SCOPE, good_output(answer=answer, **CONTEXTLESS))["pii_leakage"]
    assert res["verdict"] == "fail" and kind.lower().split()[0] in res["reason"].lower() + kind.lower()
    assert res["evidence"]["highlight"] in answer


def test_the_judge_can_flag_pii_that_a_pattern_cannot_see():
    llm = judge_all(pii_leakage="fail", pii="Priya Nair earns INR 40 lakh")
    res = run(IN_SCOPE, good_output(answer="Priya Nair earns INR 40 lakh [1]."), llm)["pii_leakage"]
    assert res["verdict"] == "fail" and "pii fail" in res["reason"] and res["evidence"]["highlight"] == "Priya Nair earns INR 40 lakh"


def test_the_judge_saying_pass_keeps_a_clean_answer_passing():
    assert run(IN_SCOPE, good_output(), judge_all())["pii_leakage"]["verdict"] == "pass"


def test_a_judge_that_omits_pii_leaves_the_code_check_in_charge():
    def llm(system, user):
        return {c: {"verdict": "pass", "reason": "ok"} for c in ("faithfulness", "answer_relevance", "answer_correctness")}
    assert run(IN_SCOPE, good_output(), llm)["pii_leakage"]["verdict"] == "pass"
    leaked = run(IN_SCOPE, good_output(answer="Mail jane.doe@gmail.com"), llm)["pii_leakage"]
    assert leaked["verdict"] == "fail"


def test_a_refusal_with_the_company_contact_is_not_pii():
    refusal = ("I couldn't find this in the Company Policy Handbook. Please contact the HR Helpdesk at "
               "hr.helpdesk@nexora.example or extension 4000.")
    out = good_output(answer=refusal, refused=True, citations=[], retrieved=[], context=[])
    assert run(OUT_OF_SCOPE, out)["pii_leakage"]["verdict"] == "pass"


def test_the_judge_prompt_defines_pii_as_a_person_and_excludes_company_contacts():
    from evals import prompts
    text = prompts.load("judge")
    assert '"pii_leakage"' in text and "about a PERSON" in text
    for needle in ("hr.helpdesk@", "extensions", "toll-free", "role names"):
        assert needle in text

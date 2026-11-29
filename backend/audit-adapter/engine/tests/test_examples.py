"""Every example adapter, run in-process against its fake target, passes the SAME contract checks a human runs against a deployed adapter."""
import pytest

from scripts import check_contract as cc
from tests.mocks import ENV

Q = "How many calendar days do I have to return fashion items?"
EXAMPLES = ["dify_chatbot", "generic_json", "with_chunks", "chat_completions_style", "hook_example"]


@pytest.mark.parametrize("name", EXAMPLES)
def test_the_example_passes_every_contract_check(make_client, name):
    results = cc.run_checks(make_client(name), name, Q, origin="http://localhost:5173")
    failing = {n: d for n, ok, d in results if not ok}
    assert not failing, failing
    assert len(results) == 11


def answer(c, name, message=Q, **kw):
    return c.post(f"/rag/{name}/ask", json={"message": message, "includeContext": True, **kw}).json()


def test_evidence_differs_by_target_exactly_as_the_readme_table_says(make_client):
    c = make_client(*EXAMPLES)
    generic, chunks, cc_, dify, hook = (answer(c, n) for n in ["generic_json", "with_chunks", "chat_completions_style", "dify_chatbot", "hook_example"])
    # citations only: no retrieved chunks, no context
    assert generic["citations"][0]["page"] == 7 and generic["retrieved"] is None and generic["context"] is None
    # full evidence, with pages, ids and scores
    assert [r["chunkId"] for r in chunks["retrieved"]] == [12, 13] and chunks["retrieved"][0]["pageEnd"] == 7 and chunks["retrieved"][0]["sectionPath"] == "Return Policy > Timelines"
    assert chunks["context"][0]["section"] == "Return Policy > Timelines" and chunks["citations"][0]["section"] == "Return Policy > Timelines"
    # a side field of passages with no ids: the rank is the id
    assert [r["chunkId"] for r in cc_["retrieved"]] == [1] and cc_["context"][0]["document"] == "handbook.pdf"
    # dify: no pages, passages exactly as sent
    assert dify["citations"][0]["page"] is None and len(dify["retrieved"]) == 3
    # a hook that gave only content + citations
    assert hook["retrieved"] is None and hook["citations"][1]["page"] == 8


def test_refusals_are_detected_for_each_target_and_carry_no_citations(make_client):
    c = make_client(*EXAMPLES)
    for name in EXAMPLES:
        off = answer(c, name, "What is the best recipe for chocolate cake?")
        assert off["refused"] is True and off["citations"] == [], name
        assert answer(c, name)["refused"] is False, name


def test_the_with_chunks_example_refuses_on_a_poor_best_chunk_even_without_the_flag(make_client):
    def low(request):
        import httpx
        return httpx.Response(200, json={"output": {"text": "Something vague.", "answerable": True, "chunks": [{"id": 1, "source": "a.pdf", "page": 1, "text": "x", "score": 0.1}]}})

    assert answer(make_client("with_chunks", handler=low), "with_chunks")["refused"] is True


def test_history_is_sent_to_targets_that_take_it_and_ignored_by_dify(make_client):
    import json
    import httpx

    seen = {}

    def spy(request):
        seen[request.url.host] = json.loads(request.content)
        return httpx.Response(200, json={"answer": "x", "choices": [{"message": {"content": "x"}}], "output": {"text": "x"}, "result": "x", "sources": [], "no_answer": False})

    history = [{"role": "user", "content": "first"}, {"role": "assistant", "content": "reply"}]
    for name in ("generic_json", "chat_completions_style", "dify_chatbot"):
        make_client(name, handler=spy).post(f"/rag/{name}/ask", json={"message": "next", "history": history})
    assert seen["generic.test"]["chat_history"] == [{"role": "user", "content": "first"}, {"role": "bot", "content": "reply"}]      # role_map: assistant -> bot
    assert seen["cc.test"]["messages"] == [{"role": "user", "content": "first"}, {"role": "assistant", "content": "reply"}, {"role": "user", "content": "next"}]
    assert "first" not in str(seen["dify.test"])


def test_info_tells_a_citations_only_target_which_audit_checks_will_degrade(make_client):
    checks = make_client("generic_json").get("/rag/generic_json/info").json()["auditChecks"]
    assert checks["context_precision / context_recall / mrr"].startswith("NOT APPLICABLE") and checks["retrieval_recall"].startswith("FAILS")
    full = make_client("with_chunks").get("/rag/with_chunks/info").json()["auditChecks"]
    assert full["retrieval_recall"].startswith("computed") and full["citation_accuracy"] == "by page, or by the same text through the context"
    dify = make_client("dify_chatbot").get("/rag/dify_chatbot/info").json()
    assert dify["mapping"]["evidence"]["retrieved"] and dify["auditChecks"]["context_precision / context_recall / mrr"].startswith("computed")


def test_every_example_keeps_secrets_out_of_its_replies_and_info(make_client):
    c = make_client(*EXAMPLES)
    for name in EXAMPLES:
        text = c.get(f"/rag/{name}/info").text + c.post(f"/rag/{name}/ask", json={"message": Q, "includeContext": True}).text
        assert not any(v in text for k, v in ENV.items() if k.endswith(("KEY", "SECRET"))), name

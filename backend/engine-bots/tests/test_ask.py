"""/ask with embeddings, Groq and the database all mocked (see conftest.rec)."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core.embeddings import ProviderError
from tests.conftest import FakePool, make_hit

URL = "/rag/company_hr_policy/ask"


def ask(client, message="How many sick leave days do I get?", history=None):
    return client.post(URL, json={"message": message, "history": history or []})


def test_response_matches_the_frontend_chat_reply_shape(client, rec):
    res = ask(client)
    assert res.status_code == 200
    body = res.json()
    assert set(body) >= {"content", "citations", "latencyMs", "refused", "queryId"}
    assert body["content"] == "You get 12 sick days per year [1]."
    assert body["refused"] is False and isinstance(body["latencyMs"], int)
    assert body["queryId"] == "11111111-1111-1111-1111-111111111111"
    assert body["citations"] == [{
        "document": "Company_Policy_Handbook_v1.0.pdf", "page": 14, "policyId": "POL-HR-003",
        "section": "Leave Policy (POL-HR-003) > Policy Details and Rules", "chunkId": 1, "score": 0.82,
    }]


def test_low_similarity_refuses_without_calling_groq(client, rec):
    rec.hits = [make_hit(1, 0.10), make_hit(2, 0.05, section_id=11)]
    body = ask(client, "What is the capital of France?").json()
    assert body["refused"] is True and body["citations"] == []
    assert body["content"].startswith("I couldn't find this in the Company Policy Handbook")
    assert rec.chat_calls == []  # no LLM call at all
    assert rec.logged[-1]["refused"] is True


def test_no_results_also_refuses(client, rec):
    rec.hits = []
    body = ask(client).json()
    assert body["refused"] is True and rec.chat_calls == []


def test_citations_come_only_from_the_blocks_the_answer_cites(client, rec):
    rec.hits = [make_hit(1, 0.9, section_id=10), make_hit(2, 0.8, section_id=11, page=15),
                make_hit(3, 0.7, section_id=12, page=16)]
    rec.answer = "First [2]. Then [1] and again [2], plus a made-up [9]."
    body = ask(client).json()
    assert [c["chunkId"] for c in body["citations"]] == [2, 1]  # cited order, no duplicates, no [3]


def test_uncited_answer_falls_back_to_all_blocks_used(client, rec):
    rec.answer = "You get 12 sick days per year."
    body = ask(client).json()
    assert [c["chunkId"] for c in body["citations"]] == [1, 2]


def test_blocks_of_the_same_parent_section_are_deduplicated(client, rec):
    rec.hits = [make_hit(1, 0.9, section_id=10), make_hit(2, 0.8, section_id=10), make_hit(3, 0.7, section_id=11)]
    ask(client)
    prompt = rec.chat_calls[0][1]["content"]
    assert "[1]" in prompt and "[2]" in prompt and "[3]" not in prompt


def test_the_prompt_has_numbered_context_blocks_and_the_system_rules(client, rec):
    ask(client)
    system, user = rec.chat_calls[0]
    assert system["role"] == "system" and "Answer ONLY" in system["content"]
    assert "[1] (POL-HR-003, p.14)" in user["content"]
    assert "Question: How many sick leave days do I get?" in user["content"]


def test_follow_up_questions_are_rewritten_using_the_last_turns(client, rec, monkeypatch):
    from core import generation

    original = generation.chat
    calls = []

    def chat(messages, model, temperature, max_tokens, attempts=3, provider="openai"):
        calls.append(messages)
        if len(calls) == 1:  # the rewrite call
            return generation.ChatResult("How many sick leave days do interns get?", None, None)
        return original(messages, model, temperature, max_tokens)

    monkeypatch.setattr(generation, "chat", chat)
    history = [{"role": "user", "content": f"q{i}"} if i % 2 == 0 else {"role": "assistant", "content": f"a{i}"}
               for i in range(12)]
    ask(client, "and for interns?", history)
    assert len(calls) == 2
    assert rec.embedded == ["How many sick leave days do interns get?"]
    rewrite_prompt = calls[0][1]["content"]
    assert "q4" in rewrite_prompt and "q2" not in rewrite_prompt  # only the last 4 turns (8 messages)


def test_no_rewrite_call_without_history(client, rec):
    ask(client)
    assert len(rec.chat_calls) == 1 and rec.embedded == ["How many sick leave days do I get?"]


def test_unknown_bot_is_404(client):
    assert client.post("/rag/nope/ask", json={"message": "hi"}).status_code == 404
    assert client.get("/rag/nope/info").status_code == 404


def test_a_logging_failure_does_not_fail_the_request(client, rec):
    rec.log_error = RuntimeError("db down")
    res = ask(client)
    assert res.status_code == 200
    assert res.json()["content"] and res.json()["queryId"] is None


def test_query_log_records_evidence_and_timings(client, rec):
    ask(client)
    row = rec.logged[-1]
    assert row["retrieved_chunk_ids"] == [1, 2] and row["similarity_scores"] == [0.82, 0.70]
    assert row["prompt_tokens"] == 100 and row["completion_tokens"] == 20
    assert row["model"] == "gpt-4o-mini" and row["bot_id"] == 7
    assert row["total_ms"] >= row["retrieval_ms"] >= 0


def test_a_provider_failure_is_a_clean_502(client, rec):
    rec.chat_error = ProviderError("The language model service is unavailable.")
    res = ask(client)
    assert res.status_code == 502
    assert res.json() == {"detail": "The language model service is unavailable."}
    assert rec.logged[-1]["error"] == "The language model service is unavailable."


def test_an_unexpected_error_is_a_clean_500(client, rec):
    rec.chat_error = ZeroDivisionError("boom")
    res = ask(client)
    assert res.status_code == 500 and res.json() == {"detail": "Internal server error"}


@pytest.mark.parametrize("payload", [
    {"message": ""},
    {"message": "   "},
    {"message": "x" * 2001},
    {"message": "hi", "history": [{"role": "user", "content": "q"}] * 21},
    {"message": "hi", "history": [{"role": "system", "content": "q"}]},
    {},
])
def test_invalid_input_is_422(client, payload):
    res = client.post(URL, json=payload)
    assert res.status_code == 422 and "Invalid request" in res.json()["detail"]


def test_boundary_inputs_are_accepted(client, rec):
    assert client.post(URL, json={"message": "x" * 2000}).status_code == 200
    turns = [{"role": "user" if i % 2 == 0 else "assistant", "content": "c"} for i in range(20)]
    assert client.post(URL, json={"message": "hi", "history": turns}).status_code == 200


def test_a_new_bot_folder_works_without_code_changes(rec, tmp_path, monkeypatch):
    """Drop rag/<slug>/config.yaml + prompt in, restart: /info and /ask work."""
    import yaml
    from core import store

    folder = tmp_path / "ecommerce_policy"
    (folder / "prompts").mkdir(parents=True)
    (folder / "config.yaml").write_text(yaml.safe_dump(
        {"kb_slug": "ecommerce_policy", "display_name": "Shop Assistant", "document_title": "Shop Policy",
         "refusal_message": "Not in the shop policy."}), encoding="utf-8")
    (folder / "prompts" / "system.txt").write_text("You are the shop bot.", encoding="utf-8")
    kb = store.KnowledgeBase(2, "ecommerce_policy", "E-commerce", "text-embedding-3-small", 1536, True, {})
    monkeypatch.setattr(store, "get_kb", lambda conn, slug: kb)
    monkeypatch.setattr(store, "kb_stats", lambda conn, kb_id: {"document": None, "lastIngestion": None})

    with TestClient(create_app(rag_root=tmp_path, pool=FakePool(), conversational_root=tmp_path / "none")) as c:
        assert c.get("/health").json()["bots"] == ["ecommerce_policy"]
        info = c.get("/rag/ecommerce_policy/info").json()
        assert info["displayName"] == "Shop Assistant" and info["knowledgeBase"]["chunkCount"] == 0
        rec.hits = []
        body = c.post("/rag/ecommerce_policy/ask", json={"message": "return window?"}).json()
        assert body["refused"] is True and body["content"] == "Not in the shop policy."

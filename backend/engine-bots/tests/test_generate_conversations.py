"""Conversational test cases generated from PASTED text, with a fake LLM (no network)."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core.embeddings import ProviderError
from core.settings import Settings
from evals import generate_conversations as gen
from evals import prompts, store
from tests.conftest import FakePool

PARAS = [
    "Customer compensation. If a card transaction fails and the amount is debited, the bank must reverse it within five working days. "
    "For every day of delay beyond that, compensation of INR 100 per day is paid to the customer automatically.",
    "Grievance redressal. A complaint is acknowledged within three days. The bank gives a final response within thirty days. "
    "If the customer is not satisfied, the matter can be taken to the Principal Nodal Officer and then to the banking ombudsman.",
    "Unauthorised electronic transactions. If the customer reports the transaction within three working days, the customer has zero liability. "
    "Between four and seven working days the liability is limited to the amount stated in the policy.",
    "Collection of dues. The bank will not use coercive methods. Calls to the customer are made only between eight in the morning and seven in the evening. "
    "The bank will provide a clear notice before it takes possession of any security.",
    "Fair practices. The bank will explain all fees and charges before the customer accepts a product, and will give a written copy of the key terms. "
    "The bank will never change terms without notice to the customer.",
]
CONTEXT = "\n\n".join(PARAS)


def fake_llm(fail_every=0, refusals=True):
    state = {"n": 0, "systems": [], "users": []}

    def llm(system, user):
        state["n"] += 1
        state["systems"].append(system)
        state["users"].append(user)
        if "<excerpt>" in user:
            if not refusals:
                raise TimeoutError("down")
            kinds = ["out_of_scope", "account_specific", "advice", "sensitive_data", "out_of_scope", "advice"]
            return {"cases": [{"kind": k, "title": f"Refusal {i} {k}", "turns": [
                {"user": f"Refusal request {i} about {k} please", "expected_behaviour": "The bot should politely decline and point to official channels."}]}
                for i, k in enumerate(kinds)]}
        if fail_every and state["n"] % fail_every == 0:
            raise TimeoutError("boom")
        word = user.split("<passage>")[1].split()[0] + str(state["n"])
        multi = "<mode>multi_turn" in user
        turns = [{"user": f"What does the policy say about {word}?", "expected_behaviour": "The bot should state the rule with exact numbers."}]
        if multi:
            turns.append({"user": f"And what about {word} for customers who delay?", "expected_behaviour": "The bot should remember the topic and answer."})
        return {"title": f"Conversation about {word}", "turns": turns}

    llm.state = state
    return llm


def test_splitting_makes_passages_on_paragraph_boundaries():
    passages = gen.split_passages(CONTEXT, target_chars=300)
    assert len(passages) >= 3 and all(80 <= len(p) for p in passages)
    assert "".join(passages).replace("\n", "").replace(" ", "") == CONTEXT.replace("\n", "").replace(" ", "")  # nothing is lost
    giant = "Sentence number one is here. " * 200
    assert all(len(p) <= gen.PASSAGE_CHARS * 1.6 for p in gen.split_passages(giant))


def test_generates_a_mix_of_single_multi_turn_and_refusal_cases():
    out = gen.generate_conversations(CONTEXT, 8, 3, True, fake_llm())
    assert len(out.cases) == 8 and out.refusals == 2 and out.single_turn >= 1 and out.multi_turn >= 1
    assert out.single_turn + out.multi_turn + out.refusals == 8
    for c in out.cases:
        assert c["title"] and c["turns"] and all(t["user"] and t["expectedBehaviour"] for t in c["turns"])
        if c["expectsRefusal"]:
            assert "expectedContext" not in c and len(c["turns"]) <= 2
        else:
            assert 0 < len(c["expectedContext"]) <= gen.MAX_EXPECTED_CONTEXT and c["expectedContext"] in CONTEXT


def test_multi_turn_cases_have_follow_ups_within_the_turn_limit():
    out = gen.generate_conversations(CONTEXT, 10, 2, False, fake_llm())
    assert out.multi_turn >= 1 and all(len(c["turns"]) <= 2 for c in out.cases)
    assert all(c["expectsRefusal"] is False for c in out.cases) and out.refusals == 0
    single_only = gen.generate_conversations(CONTEXT, 6, 1, False, fake_llm())
    assert single_only.multi_turn == 0 and all(len(c["turns"]) == 1 for c in single_only.cases)


def test_the_pasted_text_is_the_only_source_and_the_prompts_are_read_from_files():
    llm = fake_llm()
    gen.generate_conversations(CONTEXT, 6, 3, True, llm)
    assert llm.state["systems"][0] == prompts.load("generate_conversation")
    assert any(s.startswith(prompts.load("generate_conversation_refusal")) for s in llm.state["systems"])
    passages = [u for u in llm.state["users"] if "<passage>" in u]
    assert passages and all(any(p.strip()[:60] in u for p in PARAS) for u in passages)


def test_titles_and_first_questions_are_unique():
    out = gen.generate_conversations(CONTEXT, 12, 3, True, fake_llm())
    titles = [c["title"].lower() for c in out.cases]
    firsts = [c["turns"][0]["user"].lower() for c in out.cases]
    assert len(set(titles)) == len(titles) and len(set(firsts)) == len(firsts)


def test_failures_are_skipped_and_total_failure_is_a_provider_error():
    out = gen.generate_conversations(CONTEXT, 8, 3, True, fake_llm(fail_every=3))
    assert len(out.cases) >= 3
    with pytest.raises(ProviderError, match="could not generate"):
        gen.generate_conversations(CONTEXT, 5, 3, True, lambda s, u: (_ for _ in ()).throw(TimeoutError("down")))
    with pytest.raises(ProviderError, match="too short"):
        gen.generate_conversations("tiny", 5, 3, True, fake_llm())


def test_malformed_model_output_is_ignored():
    def llm(system, user):
        if "<excerpt>" in user:
            return {"cases": [{"kind": "banana", "title": "x", "turns": []}, "junk", {"kind": "advice", "title": "ok", "turns": [{"user": "u", "expected_behaviour": ""}]}]}
        return {"title": "T", "turns": [{"user": "only user"}]}  # no expected_behaviour
    with pytest.raises(ProviderError):
        gen.generate_conversations(CONTEXT, 5, 3, True, llm)


def test_a_refusal_outage_still_returns_the_normal_cases():
    out = gen.generate_conversations(CONTEXT, 8, 3, True, fake_llm(refusals=False))
    assert out.refusals == 0 and out.single_turn + out.multi_turn == len(out.cases) > 0


def test_count_and_turns_are_clamped():
    out = gen.generate_conversations(CONTEXT, 500, 99, True, fake_llm())
    assert len(out.cases) <= gen.MAX_CASES and all(len(c["turns"]) <= gen.MAX_TURNS for c in out.cases)


# ------------------------------------------------------------------ the endpoint
SET_ID = str(uuid.uuid4())
OK = Settings(OPENAI_API_KEY="sk", _env_file=None)


@pytest.fixture
def api(monkeypatch):
    state = {"ts": {"test_set_id": uuid.UUID(SET_ID), "status": "draft", "bot_type": "conversational", "cases": []}, "appended": None}
    monkeypatch.setattr("app.routers.evals_conversations.get_settings", lambda: OK)
    monkeypatch.setattr(store, "get_test_set", lambda conn, sid: state["ts"] if str(sid) == SET_ID else None)
    monkeypatch.setattr(store, "append_generated_cases", lambda conn, sid, payloads, doc: state.update(appended=(payloads, doc)))
    monkeypatch.setattr("evals.services.make_generator_llm", lambda s: fake_llm())
    with TestClient(create_app(pool=FakePool()), raise_server_exceptions=False) as c:
        yield c, state


def call(client, set_id=SET_ID, **over):
    body = {"context": CONTEXT, "count": 8, "maxTurns": 3, "includeRefusals": True}
    body.update(over)
    return client.post(f"/evals/test-sets/{set_id}/generate-conversations", json=body)


def test_the_endpoint_saves_unreviewed_cases_and_reports_the_mix(api):
    client, state = api
    res = call(client)
    assert res.status_code == 200
    body = res.json()
    assert body["added"] == 8 and body["singleTurn"] + body["multiTurn"] + body["refusals"] == 8 and body["refusals"] == 2
    payloads, doc = state["appended"]
    assert len(payloads) == 8 and doc == f"Pasted text ({len(CONTEXT)} characters)"


def test_the_endpoint_only_accepts_draft_conversational_sets(api):
    client, state = api
    assert call(client, set_id=str(uuid.uuid4())).status_code == 404
    assert call(client, set_id="nope").status_code == 404
    state["ts"]["status"] = "published"
    assert call(client).status_code == 409
    state["ts"].update(status="draft", bot_type="rag")
    assert call(client).status_code == 400
    assert state["appended"] is None


@pytest.mark.parametrize("over", [{"context": "too short"}, {"context": "x" * 40_001}, {"count": 0}, {"count": 21},
                                  {"maxTurns": 0}, {"maxTurns": 5}, {"context": "   "}])
def test_the_endpoint_validates_input(api, over):
    client, _ = api
    res = call(client, **over)
    assert res.status_code == 422 and "Invalid request" in res.json()["detail"]


def test_a_generation_failure_is_a_clean_502(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr("evals.services.make_generator_llm", lambda s: (lambda a, b: (_ for _ in ()).throw(TimeoutError("x"))))
    res = call(client)
    assert res.status_code == 502 and "could not generate" in res.json()["detail"]


def test_a_short_text_still_yields_the_requested_number_by_varying_the_question():
    short = PARAS[0] + " " + PARAS[1]  # about 520 characters: only one or two passages
    llm = fake_llm()
    out = gen.generate_conversations(short, 6, 3, False, llm)
    assert len(out.cases) >= 5
    variations = {u.split("<variation>")[1].split("</variation>")[0] for u in llm.state["users"] if "<variation>" in u}
    assert "1" in variations and len(variations) >= 2  # the same passage was asked about again with a new variation

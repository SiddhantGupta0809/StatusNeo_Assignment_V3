"""The mapping: requests built from (message, history), and the target's reply normalised to the audit contract."""
import json

import pytest

from core import mapper
from core.config import load_adapter
from core.mapper import MappingError, build_request, normalise
from tests.conftest import EXAMPLES, adapter
from tests.mocks import ENV, fixture

DIFY = load_adapter(EXAMPLES / "dify_chatbot", ENV)
EV = {"evidence_list": "items"}
ITEMS = {"citations": {"fields": {"document": "doc", "page": "pg", "chunkId": "id", "score": "s"}},
         "retrieved": {"fields": {"chunkId": "id", "page": "pg", "similarity": "s", "text": "t"}},
         "context": {"fields": {"chunkId": "id", "document": "doc", "page": "pg", "text": "t"}}}


def body(*items):
    return {"answer": "A", "items": list(items)}


# ----------------------------------------------------------------------------- requests
def test_the_dify_request_is_built_exactly_as_dify_expects():
    req = build_request(DIFY, "How many days?", [], ENV)
    assert req.method == "POST" and req.url == "https://dify.test/v1/chat-messages"
    assert req.headers == {"Authorization": "Bearer app-SECRET123"}
    assert req.json == {"query": "How many days?", "inputs": {}, "user": "audit-app", "response_mode": "blocking", "conversation_id": ""}
    assert req.used_env == {"DIFY_BASE_URL", "DIFY_API_KEY"}


def test_history_is_ignored_when_the_template_does_not_use_it():
    h = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}]
    assert build_request(DIFY, "next", h, ENV).json == build_request(DIFY, "next", [], ENV).json


def test_history_modes_list_text_messages_role_map_and_max_turns(tmp_path):
    h = [{"role": "user", "content": "q1"}, {"role": "assistant", "content": "a1"}, {"role": "user", "content": "q2"}]
    cfg = adapter(tmp_path, upstream={"body": {"h": "{{history}}", "t": "{{history_text}}", "m": "{{messages}}"}},
                  history={"max_turns": 2, "role_map": {"assistant": "ai", "user": "human"}, "role_key": "who", "content_key": "text"})
    sent = build_request(cfg, "now", h, ENV).json
    assert sent["h"] == [{"who": "ai", "text": "a1"}, {"who": "human", "text": "q2"}]            # last 2 turns, renamed
    assert sent["t"] == "Assistant: a1\nUser: q2"
    assert sent["m"] == [{"who": "ai", "text": "a1"}, {"who": "human", "text": "q2"}, {"who": "human", "text": "now"}]


def test_max_turns_zero_sends_no_history(tmp_path):
    cfg = adapter(tmp_path, upstream={"body": {"h": "{{history}}"}}, history={"max_turns": 0})
    assert build_request(cfg, "x", [{"role": "user", "content": "q"}], ENV).json == {"h": []}


def test_query_parameters_and_get_requests(tmp_path):
    cfg = adapter(tmp_path, upstream={"method": "GET", "body": None, "query": {"q": "{{message}}", "k": 5}})
    req = build_request(cfg, "hello", [], ENV)
    assert req.method == "GET" and req.params == {"q": "hello", "k": 5} and req.json is None


# ----------------------------------------------------------------------------- the REAL Dify replies (golden)
def test_the_real_answerable_dify_reply_maps_to_the_audit_contract():
    raw = fixture("dify_answerable.json")
    out = normalise(DIFY, raw, include_context=True)
    assert out["content"] == "You have 15 calendar days to return clothes or shoes." and out["refused"] is False
    assert [c["chunkId"] for c in out["citations"]] == [1, 2, 3] and all(c["document"] == "Ecommerce_Policy_Handbook_v1.0.pdf" for c in out["citations"])
    assert [round(c["score"], 3) for c in out["citations"]] == [0.783, 0.624, 0.503] and all(c["page"] is None for c in out["citations"])
    # the passage text is passed through CHARACTER FOR CHARACTER, mid-sentence fragments included
    sent = [r["content"] for r in raw["metadata"]["retriever_resources"]]
    assert [r["text"] for r in out["retrieved"]] == sent == [c["text"] for c in out["context"]]
    assert out["retrieved"][1]["text"].endswith("within 15 calendar") and out["retrieved"][0]["similarity"] == raw["metadata"]["retriever_resources"][0]["score"]
    assert [c["n"] for c in out["context"]] == [1, 2, 3] and [c["chunkId"] for c in out["context"]] == [1, 2, 3]
    assert {r["page"] for r in out["retrieved"]} == {None} and {r["pageEnd"] for r in out["retrieved"]} == {None} and out["retrieved"][0]["sectionPath"] is None


def test_the_real_off_topic_dify_reply_is_a_refusal_without_citations_but_keeps_its_evidence():
    out = normalise(DIFY, fixture("dify_off_topic.json"), include_context=True)
    assert out["content"] == "I'm sorry, but I don't have that information." and out["refused"] is True
    assert out["citations"] == []                                   # the contract: a refusal carries no citations
    assert [r["text"] for r in out["retrieved"]] == ["specification you provided.", "email.", "and packaging."]  # what Dify looked at is still evidence
    assert len(out["context"]) == 3


def test_without_include_context_the_evidence_is_null():
    out = normalise(DIFY, fixture("dify_answerable.json"), include_context=False)
    assert out["retrieved"] is None and out["context"] is None and len(out["citations"]) == 3


def test_dify_with_citations_switched_off_gives_no_evidence_rather_than_invented_evidence():
    raw = fixture("dify_answerable.json")
    del raw["metadata"]["retriever_resources"]
    out = normalise(DIFY, raw, include_context=True)
    assert out["retrieved"] is None and out["context"] is None and out["citations"] == [] and out["refused"] is False
    raw["metadata"]["retriever_resources"] = []
    out = normalise(DIFY, raw, include_context=True)
    assert out["retrieved"] == [] and out["context"] == []         # an EMPTY list is different from an absent one: retrieval ran


# ----------------------------------------------------------------------------- evidence mapping rules
def test_absent_vs_empty_lists_and_unmapped_kinds(tmp_path):
    cfg = adapter(tmp_path, response={**EV, "citations": ITEMS["citations"]})
    out = normalise(cfg, {"answer": "A", "items": [{"doc": "d", "pg": 3, "id": 7, "s": 0.5}]}, True)
    assert out["citations"] == [{"document": "d", "page": 3, "policyId": None, "section": None, "chunkId": 7, "score": 0.5}]
    assert out["retrieved"] is None and out["context"] is None      # not mapped: omitted
    assert normalise(cfg, {"answer": "A"}, True)["citations"] == []  # list absent: no citations


def test_ids_pages_and_scores_are_coerced_or_rejected_never_guessed(tmp_path):
    cfg = adapter(tmp_path, response={**EV, **ITEMS})
    out = normalise(cfg, body({"doc": "d", "pg": "12", "id": 7.0, "s": "0.5", "t": "text"}), True)
    assert out["citations"][0]["page"] == 12 and out["citations"][0]["chunkId"] == 7 and out["citations"][0]["score"] == 0.5
    for bad, what in [({"doc": "d", "pg": "p. 4", "id": 1, "t": "x"}, "page must be a whole number"), ({"doc": "d", "pg": True, "id": 1, "t": "x"}, "boolean"),
                      ({"doc": "d", "pg": 1, "id": "abc", "t": "x"}, "chunkId must be a whole number"), ({"doc": "d", "pg": 1, "id": 1, "s": "high", "t": "x"}, "must be a number"),
                      ({"doc": 5, "pg": 1, "id": 1, "t": "x"}, "document must be text")]:
        with pytest.raises(MappingError, match=what):
            normalise(cfg, body(bad), True)


def test_a_missing_id_becomes_the_passage_rank_and_dollar_index_is_the_rank(tmp_path):
    cfg = adapter(tmp_path, response={**EV, "retrieved": {"fields": {"chunkId": "$index", "text": "t"}}, "context": {"fields": {"document": "doc", "text": "t"}}})
    out = normalise(cfg, body({"t": "one", "doc": "d"}, {"t": "two", "doc": "d"}), True)
    assert [r["chunkId"] for r in out["retrieved"]] == [1, 2] and [c["chunkId"] for c in out["context"]] == [1, 2] and [c["n"] for c in out["context"]] == [1, 2]


def test_required_text_and_document_are_never_invented(tmp_path):
    cfg = adapter(tmp_path, response={**EV, **ITEMS})
    with pytest.raises(MappingError, match="retrieved\\[0\\].text is missing"):
        normalise(cfg, body({"doc": "d", "id": 1}), True)
    with pytest.raises(MappingError, match="document is missing"):
        normalise(cfg, body({"t": "x", "id": 1}), True)
    with pytest.raises(MappingError, match="must be a list"):
        normalise(cfg, {"answer": "A", "items": "nope"}, True)
    with pytest.raises(MappingError, match="must be an object"):
        normalise(cfg, {"answer": "A", "items": [1]}, True)


def test_field_specs_constants_defaults_and_fallback_paths(tmp_path):
    cfg = adapter(tmp_path, response={**EV, "citations": {"fields": {"document": {"const": "Handbook.pdf"}, "page": {"path": ["pg", "page_no"], "default": 1},
                                                                        "section": {"path": "sec", "default": "General"}}}})
    out = normalise(cfg, body({"page_no": 9}, {}), True)
    assert [(c["document"], c["page"], c["section"]) for c in out["citations"]] == [("Handbook.pdf", 9, "General"), ("Handbook.pdf", 1, "General")]


def test_page_from_text_is_an_opt_in_heuristic_that_never_overrides_a_real_page(tmp_path):
    base = {**EV, "retrieved": {"fields": {"page": "pg", "text": "t"}}}
    off = adapter(tmp_path / "a", response=base)
    assert normalise(off, body({"t": "x ... Page 12 of 40"}), True)["retrieved"][0]["page"] is None         # off by default
    on = adapter(tmp_path / "b", response={**base, "page_from_text": {"regex": "Page (\\d+) of \\d+", "text_path": "t"}})
    out = normalise(on, body({"t": "x ... Page 12 of 40"}, {"t": "no footer"}, {"t": "Page 3 of 40", "pg": 9}), True)["retrieved"]
    assert [r["page"] for r in out] == [12, None, 9]


def test_the_answer_must_exist_be_text_and_not_be_empty(tmp_path):
    cfg = adapter(tmp_path, response={"content": ["choices[0].message.content", "text"]})
    assert normalise(cfg, {"text": "ok"}, False)["content"] == "ok"            # first path that exists
    assert normalise(cfg, {"choices": [{"message": {"content": "first"}}], "text": "second"}, False)["content"] == "first"
    for reply, what in [({}, "no answer at 'choices"), ({"text": None}, "no answer"), ({"text": 5}, "must be text"), ({"text": "  "}, "empty")]:
        with pytest.raises(MappingError, match=what):
            normalise(cfg, reply, False)


# ----------------------------------------------------------------------------- refusal rules
def refusal(tmp_path, rules, reply, **extra):
    cfg = adapter(tmp_path, response={"refusal": rules, **extra})
    return normalise(cfg, reply, True)["refused"]


def test_starts_with_ignores_case_spaces_and_curly_apostrophes(tmp_path):
    rule = [{"starts_with": ["I'm sorry, but I don't have that information"]}]
    for answer in ["I'm sorry, but I don't have that information.", "  i’m sorry, but i don’t have that information", "I’M SORRY,   BUT I DON'T HAVE THAT INFORMATION"]:
        assert refusal(tmp_path, rule, {"answer": answer}) is True
    for answer in ["Sorry, I'm sorry, but I don't have that information.", "You have 15 days.", "I'm sorry for the wait. I don't have that"]:
        assert refusal(tmp_path, rule, {"answer": answer}) is False          # only an OPENING counts


def test_matches_path_empty_and_score_rules(tmp_path):
    assert refusal(tmp_path, [{"matches": "^(no|nope)\\b"}], {"answer": "Nope."}) is True
    assert refusal(tmp_path, [{"path": "flag", "equals": False}], {"answer": "a", "flag": False}) is True
    assert refusal(tmp_path, [{"path": "flag", "equals": False}], {"answer": "a", "flag": True}) is False
    assert refusal(tmp_path, [{"path": "flag", "equals": False}], {"answer": "a"}) is False                  # a missing field is not a refusal
    assert refusal(tmp_path, [{"path": "flag", "truthy": True}], {"answer": "a", "flag": "yes"}) is True
    assert refusal(tmp_path, [{"path": "flag", "truthy": False}], {"answer": "a", "flag": 0}) is True
    assert refusal(tmp_path, [{"empty": "items"}], {"answer": "a", "items": []}) is True
    assert refusal(tmp_path, [{"empty": "items"}], {"answer": "a"}) is True
    assert refusal(tmp_path, [{"empty": "items"}], {"answer": "a", "items": [1]}) is False
    score_cfg = {**EV, "retrieved": {"fields": {"similarity": "s", "text": "t"}}}
    assert refusal(tmp_path, [{"min_best_score": 0.4}], body({"s": 0.3, "t": "x"}, {"s": 0.2, "t": "y"}), **score_cfg) is True
    assert refusal(tmp_path, [{"min_best_score": 0.4}], body({"s": 0.3, "t": "x"}, {"s": 0.6, "t": "y"}), **score_cfg) is False   # the BEST passage counts
    assert refusal(tmp_path, [{"min_best_score": 0.4}], body({"t": "x"}), **score_cfg) is False                                # no score: cannot judge


def test_rules_combine_with_or_and_no_rules_never_refuse(tmp_path):
    rules = [{"matches": "^I do not know"}, {"path": "flag", "equals": True}]
    assert refusal(tmp_path, rules, {"answer": "fine", "flag": True}) is True
    assert refusal(tmp_path, rules, {"answer": "I do not know.", "flag": False}) is True
    assert refusal(tmp_path, rules, {"answer": "fine", "flag": False}) is False
    assert refusal(tmp_path, [], {"answer": "I do not know."}) is False


def test_a_refusal_drops_citations_but_keeps_retrieved_and_context(tmp_path):
    cfg = adapter(tmp_path, response={**EV, **ITEMS, "refusal": [{"matches": "^no"}]})
    out = normalise(cfg, {"answer": "no", "items": [{"doc": "d", "pg": 1, "id": 1, "s": 0.2, "t": "x"}]}, True)
    assert out["refused"] and out["citations"] == [] and len(out["retrieved"]) == 1 and len(out["context"]) == 1


# ----------------------------------------------------------------------------- sessions and hook replies
def test_session_ids_are_read_from_the_session_reply(tmp_path):
    cfg = adapter(tmp_path, session={"create": {"url": "https://t.test/s"}, "id_path": "data.id"})
    assert mapper.session_id_from(cfg, {"data": {"id": 42}}) == "42"
    for bad in ({}, {"data": {"id": None}}, {"data": {"id": ""}}, {"data": {"id": {"x": 1}}}):
        with pytest.raises(MappingError, match="no id at 'data.id'"):
            mapper.session_id_from(cfg, bad)


def test_the_normalised_reply_is_plain_json():
    json.dumps(normalise(DIFY, fixture("dify_answerable.json"), True))


# ----------------------------------------------------------------------------- Dify words its refusals differently on every call (real replies)
@pytest.mark.parametrize("answer", [
    "I'm sorry, but I don't have that information.",                       # real reply 1
    "I'm sorry, but I don't have information on chocolate cake recipes.",  # real reply 2 (the raw reply of the third call)
    "I'm sorry, but I can't provide a recipe for chocolate cake.",         # real reply 3 (the SAME question, asked again)
    "I’m sorry, but I can’t help with that.",                              # curly apostrophes
    "I'm sorry, but I cannot answer that from the handbook.",
])
def test_every_refusal_wording_seen_from_dify_is_detected(answer):
    raw = fixture("dify_off_topic_variant.json")
    raw["answer"] = answer
    out = normalise(DIFY, raw, include_context=True)
    assert out["refused"] is True and out["citations"] == [] and len(out["retrieved"]) == 3


@pytest.mark.parametrize("answer", [
    "You have 15 calendar days to return clothes or shoes.",
    "Sorry about the delay: refunds take 7 working days.",
    "I'm happy to help: returns are free for 15 days.",
])
def test_an_ordinary_answer_is_not_mistaken_for_a_refusal(answer):
    raw = fixture("dify_answerable.json")
    raw["answer"] = answer
    assert normalise(DIFY, raw, include_context=True)["refused"] is False


def test_the_third_real_off_topic_reply_is_kept_character_for_character():
    out = normalise(DIFY, fixture("dify_off_topic_variant.json"), include_context=True)
    assert [r["text"] for r in out["retrieved"]] == ["specification you provided.", "choose the request type.", "email."]
    assert [round(r["similarity"], 3) for r in out["retrieved"]] == [0.352, 0.243, 0.241]

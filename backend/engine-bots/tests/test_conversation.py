"""A conversational web-search turn and the /chat endpoint. OpenAI (analysis + web search) and the DB are mocked."""
import json
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from app.main import create_app
from core import conversation, generation, store, web_search
from core.bot_config import BotConfigError, load_bot_config
from core.embeddings import ProviderError
from core.generation import ChatResult
from tests.conftest import FakePool

BOT_DIR = Path(__file__).resolve().parent.parent / "conversational" / "hdfc_bank_policies"
URL = "/chat/hdfc_bank_policies/messages"
OFFICIAL = "https://www.hdfc.bank.in/need-help/grievance-redressal"
THIRD = "https://www.example-news.com/hdfc-complaints"


@pytest.fixture(scope="module")
def cfg():
    return load_bot_config(BOT_DIR)


def response(*parts, searches=1, tokens=(8000, 300)):
    """A fake Responses API reply. `parts` are plain text or (title, url) tuples that become inline citation links."""
    text, notes = "", []
    for part in parts:
        if isinstance(part, str):
            text += part
        else:
            title, url = part
            link = f"([{title}]({url}?utm_source=openai))"
            notes.append(NS(type="url_citation", start_index=len(text), end_index=len(text) + len(link), url=url + "?utm_source=openai", title=title))
            text += link
    out = [NS(type="web_search_call")] * searches + [NS(type="message", content=[NS(type="output_text", text=text, annotations=notes)])]
    return NS(output=out, output_text=text, usage=NS(input_tokens=tokens[0], output_tokens=tokens[1]))


class Bot:
    """Scripts the analysis call, the web search call and the DB log."""

    def __init__(self):
        self.analysis = {"intent": "policy_question", "standalone_question": "What is HDFC Bank's complaint resolution time?",
                         "shared_sensitive_data": False}
        self.analysis_text: str | None = None
        self.analysis_error: Exception | None = None
        self.search_error: Exception | None = None
        self.reply = response("HDFC Bank gives a final response within 30 days ", ("Grievance Redressal", OFFICIAL), ".")
        self.chat_calls: list[dict] = []
        self.search_calls: list[dict] = []
        self.logged: list[dict] = []


@pytest.fixture
def bot(monkeypatch):
    b = Bot()
    monkeypatch.setattr(store, "get_bot_id", lambda conn, kb_id, name: 9)
    monkeypatch.setattr(store, "log_query", lambda conn, **f: (b.logged.append(f), "11111111-1111-1111-1111-111111111111")[1])

    def fake_chat(messages, model, temperature, max_tokens, attempts=3, provider="openai"):
        b.chat_calls.append({"messages": messages, "model": model, "provider": provider})
        if b.analysis_error:
            raise b.analysis_error
        return ChatResult(b.analysis_text if b.analysis_text is not None else json.dumps(b.analysis), 20, 10)
    monkeypatch.setattr(generation, "chat", fake_chat)

    def create(**kwargs):
        b.search_calls.append(kwargs)
        if b.search_error:
            raise b.search_error
        return b.reply
    monkeypatch.setattr(web_search, "_client", lambda: NS(responses=NS(create=create)))
    return b


@pytest.fixture
def client(bot):
    with TestClient(create_app(pool=FakePool()), raise_server_exceptions=False) as c:
        yield c


def post(client, message="How long does HDFC take to resolve a complaint?", history=None):
    return client.post(URL, json={"message": message, "history": history or []})


# ------------------------------------------------------------------ configuration and models
def test_the_bot_is_a_web_search_bot_on_gpt_4o_mini(cfg):
    assert cfg.generation.provider == "openai" and cfg.generation.model == "gpt-4o-mini"
    assert cfg.search is not None and cfg.search.max_tool_calls == 2 and cfg.search.context_size == "medium" and cfg.search.country == "IN"
    assert cfg.conversation is not None and "reliable source" in cfg.refusal_message


def test_analysis_and_search_both_use_gpt_4o_mini(client, bot):
    post(client)
    assert [c["model"] for c in bot.chat_calls] == ["gpt-4o-mini"] and bot.search_calls[0]["model"] == "gpt-4o-mini"


def test_a_web_search_config_is_validated(tmp_path):
    folder = tmp_path / "bot_x"
    shutil.copytree(BOT_DIR, folder, ignore=shutil.ignore_patterns("__pycache__"))
    cfg = yaml.safe_load((folder / "config.yaml").read_text())
    cfg["kb_slug"] = "bot_x"
    for bad, key in (({"max_tool_calls": 0}, "max_tool_calls"), ({"context_size": "huge"}, "context_size"), ({"country": "INDIA"}, "country"),
                     ({"allowed_domains": ["hdfcbank.com"]}, "allowed_domains")):  # filters are not supported by gpt-4o-mini
        (folder / "config.yaml").write_text(yaml.safe_dump({**cfg, "search": {**cfg["search"], **bad}}))
        with pytest.raises(BotConfigError, match=key):
            load_bot_config(folder)


# ------------------------------------------------------------------ the web search call
def test_the_search_call_uses_the_configured_tool_settings(client, bot, cfg):
    post(client, "and for credit cards?", [{"role": "user", "content": "How do I complain?"}, {"role": "assistant", "content": "Write to the bank."}])
    call = bot.search_calls[0]
    tool = call["tools"][0]
    assert tool == {"type": "web_search", "search_context_size": "medium", "user_location": {"type": "approximate", "country": "IN"}}
    assert "filters" not in tool  # the whole web: gpt-4o-mini does not support domain filters
    assert call["max_tool_calls"] == 2 and call["include"] == ["web_search_call.action.sources"]
    assert call["instructions"] == cfg.system_prompt and "OFFICIAL" in call["instructions"]
    assert [m["role"] for m in call["input"]] == ["user", "assistant", "user"]
    assert call["input"][-1]["content"] == "What is HDFC Bank's complaint resolution time?"  # the standalone question
    assert call["temperature"] == cfg.generation.temperature and call["max_output_tokens"] == cfg.generation.max_tokens


# ------------------------------------------------------------------ parsing
def test_sources_are_numbered_deduplicated_cleaned_and_labelled():
    r = response("A ", ("Grievance", OFFICIAL), " and B ", ("News", THIRD), " and again A ", ("Grievance", OFFICIAL), ".")
    out = web_search.parse_response(r, ["hdfcbank.com", "hdfc.bank.in"])
    assert out.text == "A [1] and B [2] and again A [1]."
    assert [(s.title, s.url, s.source_type) for s in out.sources] == [("Grievance", OFFICIAL, "official"), ("News", THIRD, "third_party")]
    assert out.searches == 1 and out.prompt_tokens == 8000 and out.completion_tokens == 300


def test_url_cleaning_and_the_official_label():
    assert web_search.clean_url("https://a.com/p?x=1&utm_source=openai&utm_medium=z#frag") == "https://a.com/p?x=1#frag"
    assert web_search.clean_url("https://a.com/p?utm_source=openai") == "https://a.com/p"
    official = ["hdfcbank.com", "hdfc.bank.in"]
    for url, expected in (("https://www.hdfcbank.com/x", "official"), ("https://hdfcbank.com/x", "official"), ("https://hdfc.bank.in/x", "official"),
                          ("https://hdfcbank.com.evil.com/x", "third_party"), ("https://nothdfcbank.com/x", "third_party"), ("https://other.com/hdfcbank.com", "third_party")):
        assert web_search.source_type(url, official) == expected, url


def test_an_answer_without_citations_has_no_sources():
    out = web_search.parse_response(response("HDFC Bank probably takes 10 days."), ["hdfcbank.com"])
    assert out.sources == [] and out.text == "HDFC Bank probably takes 10 days."


def test_unexpected_annotation_spans_leave_the_text_alone():
    r = response("Plain text answer.")
    r.output[-1].content[0].annotations = [NS(type="url_citation", start_index=500, end_index=900, url="https://a.com/x", title="A"),
                                           NS(type="file_citation", start_index=0, end_index=3)]
    out = web_search.parse_response(r, [])
    assert out.text == "Plain text answer." and [s.url for s in out.sources] == ["https://a.com/x"]


# ------------------------------------------------------------------ a turn
def test_a_policy_question_is_searched_and_cited(client, bot):
    body = post(client).json()
    assert body["intent"] == "policy_question" and body["refused"] is False
    assert body["content"] == "HDFC Bank gives a final response within 30 days [1]."
    assert body["citations"] == [{"document": "Grievance Redressal", "url": OFFICIAL, "sourceType": "official"}]
    assert body["queryId"] and isinstance(body["latencyMs"], int) and len(bot.search_calls) == 1


@pytest.mark.parametrize("intent, phrase", [("out_of_scope", "only help with questions about HDFC Bank"),
                                            ("account_specific", "can't see or change anyone's accounts"),
                                            ("advice", "can't give financial, legal or tax advice")])
def test_refusal_intents_never_call_the_web_search(client, bot, intent, phrase):
    bot.analysis = {"intent": intent, "standalone_question": "x", "shared_sensitive_data": False}
    body = post(client, "What is my balance?").json()
    assert body["refused"] is True and body["intent"] == intent and body["citations"] == [] and phrase in body["content"]
    assert bot.search_calls == [] and len(bot.chat_calls) == 1
    if intent != "out_of_scope":
        assert "official website or app" in body["content"] and "{official_channels}" not in body["content"]


def test_a_greeting_is_answered_without_a_search(client, bot):
    bot.analysis = {"intent": "greeting", "standalone_question": "Hi", "shared_sensitive_data": False}
    body = post(client, "Hi").json()
    assert "unofficial demo assistant" in body["content"] and "live web search" in body["content"] and body["refused"] is False
    assert bot.search_calls == []


def test_an_unsourced_answer_is_never_returned(client, bot):
    bot.reply = response("HDFC Bank takes around 10 days, I believe.")  # no citations: answered from memory
    body = post(client).json()
    assert body["refused"] is True and body["citations"] == []
    assert body["content"].startswith("I couldn't find a reliable source for this") and "10 days" not in body["content"]


def test_the_model_saying_it_found_nothing_is_a_refusal(client, bot):
    bot.reply = response("I couldn't find a reliable source for this. Please check the official HDFC Bank website ", ("Home", OFFICIAL), ".")
    body = post(client).json()
    assert body["refused"] is True and body["citations"] == [] and body["content"].startswith("I couldn't find a reliable source")


def test_third_party_sources_are_labelled_so_the_user_can_see_it(client, bot):
    bot.reply = response("A news site says 15 days ", ("Complaints explained", THIRD), ".")
    assert post(client).json()["citations"][0]["sourceType"] == "third_party"


def test_a_follow_up_is_searched_as_its_standalone_question(client, bot):
    bot.analysis["standalone_question"] = "How long does an HDFC credit card complaint take to resolve?"
    history = [{"role": "user", "content": "How do I complain about my credit card?"}, {"role": "assistant", "content": "Write to the grievance officer."}]
    post(client, "and how long does it take?", history)
    assert bot.search_calls[0]["input"][-1]["content"] == "How long does an HDFC credit card complaint take to resolve?"
    assert "How do I complain about my credit card?" in bot.chat_calls[0]["messages"][1]["content"]


def test_only_the_last_turns_are_used(client, bot, cfg):
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"turn-{i}"} for i in range(20)]
    post(client, "ok?", history)
    keep = cfg.history.max_turns * 2
    sent = json.dumps(bot.search_calls[0]["input"]) + bot.chat_calls[0]["messages"][1]["content"]
    assert f"turn-{20 - keep}" in sent and f"turn-{19 - keep}" not in sent


@pytest.mark.parametrize("text", ["not json at all", '{"intent": "banana"}', "[]", ""])
def test_a_bad_analysis_reply_falls_back_to_a_policy_question(client, bot, text):
    bot.analysis_text = text
    body = post(client, "What is the compensation for a failed UPI payment?").json()
    assert body["intent"] == "policy_question" and len(bot.search_calls) == 1
    assert bot.search_calls[0]["input"][-1]["content"] == "What is the compensation for a failed UPI payment?"  # the raw message


def test_an_analysis_outage_does_not_break_the_turn(client, bot):
    bot.analysis_error = ProviderError("down")
    assert post(client).json()["intent"] == "policy_question" and len(bot.search_calls) == 1


# ------------------------------------------------------------------ sensitive data
@pytest.mark.parametrize("message", ["My OTP is 482913, why was money debited?", "my card 4111 1111 1111 1111 was charged",
                                     "PAN ABCDE1234F and aadhaar 1234 5678 9012", "account number 123456789012 is blocked"])
def test_sensitive_data_is_redacted_before_any_model_or_log_sees_it(client, bot, message):
    body = post(client, message).json()
    seen = json.dumps([c["messages"] for c in bot.chat_calls]) + json.dumps(bot.search_calls, default=str) + json.dumps(bot.logged, default=str)
    for secret in ("482913", "4111 1111 1111 1111", "ABCDE1234F", "1234 5678 9012", "123456789012"):
        assert secret not in seen and secret not in body["content"]
    assert "never share OTPs" in body["content"] and "[redacted]" in seen


def test_the_model_can_flag_sensitive_data_too(client, bot):
    bot.analysis = {"intent": "policy_question", "standalone_question": "q", "shared_sensitive_data": True}
    assert "never share OTPs" in post(client, "my secret word is rainbow").json()["content"]


@pytest.mark.parametrize("text", ["my otp is 482913", "OTP: 482913", "pin 4821", "the CVV is 123", "password is 998877"])
def test_secrets_written_in_ordinary_sentences_are_redacted(text):
    clean, found = conversation.redact_sensitive(text)
    assert found and "[redacted]" in clean and not any(ch.isdigit() for ch in clean)


def test_ordinary_numbers_and_postal_pin_codes_are_left_alone():
    text = "The limit is INR 5,00,000 and the reversal is due in 5 days (T+5)."
    assert conversation.redact_sensitive(text) == (text, False)
    assert conversation.redact_sensitive("Which branch is near PIN code 560001?")[1] is False


# ------------------------------------------------------------------ logging and errors
def test_every_turn_is_logged_with_its_sources_and_without_a_knowledge_base(client, bot):
    post(client)
    row = bot.logged[-1]
    assert row["kb_id"] is None  # a web-search bot has no knowledge base
    assert row["kb_id"] is None and row["model"] == "gpt-4o-mini" and row["prompt_tokens"] == 8000 and row["refused"] is False
    assert row["web_sources"] == [{"title": "Grievance Redressal", "url": OFFICIAL, "sourceType": "official"}]
    assert row["total_ms"] >= 0 and row["history_turns"] == 0 and row["question"] == "What is HDFC Bank's complaint resolution time?"


def test_a_refused_turn_logs_no_sources(client, bot):
    bot.reply = response("From memory only.")
    post(client)
    assert bot.logged[-1]["web_sources"] is None and bot.logged[-1]["refused"] is True


def test_a_logging_failure_never_fails_the_turn(client, bot, monkeypatch):
    monkeypatch.setattr(store, "log_query", lambda conn, **f: (_ for _ in ()).throw(RuntimeError("db down")))
    res = post(client)
    assert res.status_code == 200 and res.json()["queryId"] is None and res.json()["content"]


def test_the_bot_works_without_a_database(bot):
    with TestClient(create_app(), raise_server_exceptions=False) as c:  # no pool: nothing is logged
        res = post(c)
    assert res.status_code == 200 and res.json()["queryId"] is None and res.json()["citations"]


def test_a_search_failure_is_a_clean_502_and_is_logged(client, bot):
    bot.search_error = ProviderError("The search service is unavailable.")
    res = post(client)
    assert res.status_code == 502 and res.json() == {"detail": "The search service is unavailable."}
    assert bot.logged[-1]["error"] == "The search service is unavailable."


def test_openai_errors_become_provider_errors(monkeypatch, cfg):
    import openai

    class Boom:
        def create(self, **kw):
            raise openai.BadRequestError("rejected", response=httpx.Response(400, request=httpx.Request("POST", "https://api.openai.com/v1/responses")), body=None)
    monkeypatch.setattr(web_search, "_client", lambda: NS(responses=Boom()))
    with pytest.raises(ProviderError, match="search service is unavailable"):
        web_search.search_answer(cfg, [], "q")


def test_an_unexpected_error_is_a_clean_500(client, bot):
    bot.search_error = ZeroDivisionError("boom")
    res = post(client)
    assert res.status_code == 500 and res.json() == {"detail": "Internal server error"}


# ------------------------------------------------------------------ the API surface
def test_unknown_bot_and_bad_input(client):
    assert client.post("/chat/nope/messages", json={"message": "hi"}).status_code == 404
    assert client.get("/chat/nope/info").status_code == 404
    assert client.post("/rag/hdfc_bank_policies/ask", json={"message": "hi"}).status_code == 404  # not a RAG bot
    for bad in ({"message": ""}, {"message": "   "}, {"message": "x" * 2001}, {},
                {"message": "hi", "history": [{"role": "user", "content": "q"}] * 21},
                {"message": "hi", "history": [{"role": "system", "content": "q"}]}):
        res = client.post(URL, json=bad)
        assert res.status_code == 422 and "Invalid request" in res.json()["detail"]


def test_info_reports_the_model_and_search_settings(client):
    body = client.get("/chat/hdfc_bank_policies/info").json()
    assert body["models"] == {"generation": "gpt-4o-mini"} and body["search"]["maxToolCalls"] == 2
    assert "hdfc.bank.in" in body["search"]["officialDomains"] and body["displayName"].startswith("HDFC Bank Policy Assistant")


def test_health_lists_both_kinds_of_bot(client):
    assert client.get("/health").json()["bots"] == ["company_hr_policy", "hdfc_bank_policies"]


def test_a_new_web_search_bot_folder_is_discovered_without_code_changes(bot, tmp_path):
    folder = tmp_path / "other_bank"
    shutil.copytree(BOT_DIR, folder, ignore=shutil.ignore_patterns("__pycache__"))
    cfg = yaml.safe_load((folder / "config.yaml").read_text())
    cfg["kb_slug"] = "other_bank"
    (folder / "config.yaml").write_text(yaml.safe_dump(cfg))
    with TestClient(create_app(pool=FakePool(), conversational_root=tmp_path)) as c:
        assert "other_bank" in c.get("/health").json()["bots"]
        assert c.post("/chat/other_bank/messages", json={"message": "hi"}).status_code == 200


def test_the_same_slug_in_both_kinds_stops_the_deploy(tmp_path):
    shutil.copytree(BOT_DIR, tmp_path / "company_hr_policy", ignore=shutil.ignore_patterns("__pycache__"))
    cfg = yaml.safe_load((tmp_path / "company_hr_policy" / "config.yaml").read_text())
    cfg["kb_slug"] = "company_hr_policy"
    (tmp_path / "company_hr_policy" / "config.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(RuntimeError, match="both rag/ and conversational/"):
        with TestClient(create_app(pool=FakePool(), conversational_root=tmp_path)):
            pass

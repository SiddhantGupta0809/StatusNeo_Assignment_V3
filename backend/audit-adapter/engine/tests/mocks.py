"""Fake target bots for the tests (httpx.MockTransport handlers). The Dify one replays the human's two REAL replies; the others are built from the shapes in
the example configs. Every handler checks what the adapter SENT (auth header, body shape) so a wrong request fails loudly."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ENV = {
    "DIFY_BASE_URL": "https://dify.test/v1", "DIFY_API_KEY": "app-SECRET123",
    "GENERIC_BOT_URL": "https://generic.test", "GENERIC_BOT_KEY": "gk-SECRET456",
    "CHUNKS_BOT_URL": "https://chunks.test", "CHUNKS_BOT_KEY": "ck-SECRET789",
    "CC_BOT_URL": "https://cc.test", "CC_BOT_KEY": "cc-SECRET000",
    "HOOK_BOT_URL": "https://hook.test", "HOOK_BOT_SECRET": "hook-SECRET111",
}
SECRETS = [v for k, v in ENV.items() if k.endswith(("KEY", "SECRET"))]


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def off_topic(question: str) -> bool:
    return "chocolate" in question.lower()


def dify(request: httpx.Request) -> httpx.Response:
    assert request.method == "POST" and request.url.path == "/v1/chat-messages", request.url
    assert request.headers["authorization"] == f"Bearer {ENV['DIFY_API_KEY']}"
    body = json.loads(request.content)
    assert body["response_mode"] == "blocking" and body["conversation_id"] == "" and body["inputs"] == {} and body["user"] == "audit-app", body
    return httpx.Response(200, json=fixture("dify_off_topic.json" if off_topic(body["query"]) else "dify_answerable.json"))


def generic(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/ask" and request.headers["x-api-key"] == ENV["GENERIC_BOT_KEY"]
    body = json.loads(request.content)
    assert isinstance(body["chat_history"], list)
    if off_topic(body["query"]):
        return httpx.Response(200, json={"answer": "I do not know.", "sources": [], "no_answer": True})
    return httpx.Response(200, json={"answer": "Fashion items can be returned within 15 calendar days.", "no_answer": False,
                                     "sources": [{"title": "handbook.pdf", "page_no": 7, "score": 0.91}]})


CHUNKS = [{"id": 12, "source": "handbook.pdf", "page": 7, "page_end": 7, "text": "Fashion products can be returned within 15 calendar days of delivery.",
           "score": 0.81, "heading": "Return Policy > Timelines"},
          {"id": 13, "source": "handbook.pdf", "page": 8, "page_end": 8, "text": "Electronics can be returned within 7 calendar days.", "score": 0.55, "heading": "Return Policy > Electronics"}]


def with_chunks(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/query" and request.headers["authorization"] == f"Bearer {ENV['CHUNKS_BOT_KEY']}"
    q = json.loads(request.content)["question"]
    if off_topic(q):
        return httpx.Response(200, json={"output": {"text": "No answer.", "answerable": False, "chunks": [{**CHUNKS[1], "id": 99, "score": 0.11}]}})
    return httpx.Response(200, json={"output": {"text": "Fashion items can be returned within 15 calendar days [1].", "answerable": True, "chunks": CHUNKS}})


def chat_completions(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/v1/chat/completions" and request.headers["authorization"] == f"Bearer {ENV['CC_BOT_KEY']}"
    body = json.loads(request.content)
    assert body["messages"][-1]["role"] == "user" and body["model"] == "support-rag"
    if off_topic(body["messages"][-1]["content"]):
        return httpx.Response(200, json={"choices": [{"message": {"content": "I do not know the answer to that."}}],
                                         "retrieval": {"passages": [{"doc": "handbook.pdf", "page": 3, "text": "unrelated", "score": 0.1}]}})
    return httpx.Response(200, json={"choices": [{"message": {"content": "Fashion items can be returned within 15 calendar days."}}],
                                     "retrieval": {"passages": [{"doc": "handbook.pdf", "page": 7, "text": "Fashion products can be returned within 15 calendar days of delivery.", "score": 0.8}]}})


def hook_bot(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/ask"
    body = json.loads(request.content)
    expected = hashlib.sha256((ENV["HOOK_BOT_SECRET"] + body["q"]).encode()).hexdigest()
    assert request.headers["x-signature"] == expected, "the hook must sign the request"
    if off_topic(body["q"]):
        return httpx.Response(200, json={"result": "I do not know"})
    return httpx.Response(200, json={"result": "Returns take 15 days ||| handbook.pdf#p7;handbook.pdf#p8"})


HOSTS = {"dify.test": dify, "generic.test": generic, "chunks.test": with_chunks, "cc.test": chat_completions, "hook.test": hook_bot}  # by target host


def route(request: httpx.Request) -> httpx.Response:
    return HOSTS[request.url.host](request)

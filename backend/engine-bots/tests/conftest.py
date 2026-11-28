"""Shared fixtures. Nothing here needs a network, a database or an API key."""
from __future__ import annotations

import contextlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import create_app
from core import embeddings, generation, store
from core.bot_config import load_bot_config
from core.generation import ChatResult
from core.parsing import Page

REAL_BOT_DIR = Path(__file__).resolve().parent.parent / "rag" / "company_hr_policy"


@pytest.fixture(autouse=True)
def _never_open_a_real_pool(monkeypatch, request):
    """A developer's .env may hold a real DATABASE_URL: unit tests must never use it."""
    if "integration" not in request.keywords:
        monkeypatch.setattr(db, "build_pool", lambda settings: None)


# ----------------------------------------------------------------------------- fake DB / providers
class FakeConn:
    """Answers the two statements /health runs."""

    def execute(self, sql, *a, **k):
        self._sql = sql
        return self

    def fetchone(self):
        return ("0.8.2",) if "pg_extension" in self._sql else (1,)


class FakePool:
    def __init__(self):
        self.opened = 0

    @contextlib.contextmanager
    def connection(self, timeout=None):
        self.opened += 1
        yield FakeConn()


def make_hit(chunk_id=1, similarity=0.8, content="You get 12 sick days per year.",
             section_id=10, chunk_type="text", page=14, policy="POL-HR-003",
             path="Leave Policy (POL-HR-003) > Policy Details and Rules"):
    return store.Hit(
        chunk_id=chunk_id, document_id="doc-1", document_title="Company Policy Handbook",
        content=content, section_heading="Policy Details and Rules", policy_id=policy,
        page_start=page, page_end=page, chunk_type=chunk_type, section_id=section_id,
        section_path=path, similarity=similarity, score=0.03,
    )


class Recorder:
    """Collects what the mocked providers/DB were asked to do."""

    def __init__(self):
        self.chat_calls: list[list[dict]] = []
        self.embedded: list[str] = []
        self.logged: list[dict] = []
        self.hits = [make_hit(1, 0.82), make_hit(2, 0.70, section_id=11, content="Carry forward 10 days.")]
        self.answer = "You get 12 sick days per year [1]."
        self.log_error: Exception | None = None
        self.chat_error: Exception | None = None


@pytest.fixture
def rec(monkeypatch) -> Recorder:
    r = Recorder()
    kb = store.KnowledgeBase(1, "company_hr_policy", "Company HR Policy", "text-embedding-3-small",
                             1536, True, {})
    monkeypatch.setattr(store, "get_kb", lambda conn, slug: kb if slug == "company_hr_policy" else None)
    monkeypatch.setattr(store, "get_bot_id", lambda conn, kb_id, name: 7)
    monkeypatch.setattr(store, "search_chunks", lambda conn, kb_id, q, vec, k: r.hits)
    monkeypatch.setattr(store, "get_sections", lambda conn, ids: {})

    def fake_log(conn, **fields):
        if r.log_error:
            raise r.log_error
        r.logged.append(fields)
        return "11111111-1111-1111-1111-111111111111"

    monkeypatch.setattr(store, "log_query", fake_log)

    def fake_embed(text, model):
        r.embedded.append(text)
        return [0.0] * 1536

    monkeypatch.setattr(embeddings, "embed_query", fake_embed)

    def fake_chat(messages, model, temperature, max_tokens, attempts=3, provider="openai"):
        r.chat_calls.append(messages)
        if r.chat_error:
            raise r.chat_error
        return ChatResult(text=r.answer, prompt_tokens=100, completion_tokens=20)

    monkeypatch.setattr(generation, "chat", fake_chat)
    return r


@pytest.fixture
def client(rec):
    app = create_app(pool=FakePool())
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="session")
def hr_config():
    return load_bot_config(REAL_BOT_DIR)


# ----------------------------------------------------------------------------- synthetic PDF pages
def synthetic_pages() -> list[Page]:
    """A tiny handbook with the same quirks as the real one (glued clauses, lost heading markers)."""
    total = 8

    def page(n: int, body: str, footer_policy: str | None = None) -> Page:
        footer = (footer_policy + "\n\n" if footer_policy else "") + f"Internal – Confidential\n\nPage {n} of {total}\n"
        return Page(n, f"Company Internal Policy Handbook\n\n**Acme Ltd.**\n\n{body}\n\n{footer}")

    clause = "must submit the form to HR within five working days of the event and keep a copy"
    return [
        Page(1, "Acme Ltd.\n\n# **Company Internal Policy Handbook**\n\nCover Secret Text\n"),
        page(2, "## **Document Control**\n\nDocument control body text that must disappear.", None),
        page(3, "## **Table of Contents**\n\n|.  .  .  .  .  .  .<br>1.1 Leave Policy – Purpose|. . . 4|\n"),
        page(4,
             "## **1. Leave Policy**\n\nPolicy ID: POL-HR-001 | Version: 1.0\n\n"
             "#### **1.1 Leave Policy – Purpose**\n\n- **1.1.1** Leave exists for rest.\n\n"
             "#### **1.2 Leave Policy – Scope and Eligibility**\n\n- **1.2.1** It applies to all staff.\n\n"
             "#### **1.4 Leave Policy – Policy Details and Rules**\n\n"
             "##### **1.4.1 Leave Policy – Sick Leave**\n\n"
             + "\n\n".join(f"- **1.4.1.{i}** You {clause} number {i}." for i in range(1, 8))
             + "\n\n##### **1.4.2 Leave Policy – Casual Leave**\n\n"
             + "\n\n".join(f"- **1.4.2.{i}** Casual leave {clause} number {i}." for i in range(1, 5)),
             None),
        # lost heading marker + glued clauses, as pymupdf4llm produces after a page break
        page(5,
             "- **1.4.3 Leave Policy – Carry Forward**\n\n"
             "- **1.4.3.1** Unused leave lapses on 31 December. **1.4.3.2** Ten days may be carried forward.\n\n"
             "#### **1.10 Leave Policy – Frequently Asked Questions**\n\n"
             "- **1.10.1 Q: How many sick days?**\n\n   - A: Twelve days per year.\n\n"
             "- **1.10.2 Q: Can I carry leave forward?**\n\nA: Yes, up to ten days.\n",
             None),
        page(6,
             "## **2. Expense Policy**\n\nPolicy ID: POL-FIN-002 | Version: 1.0\n\n"
             "#### **2.1 Expense Policy – Purpose**\n\n- **2.1.1** Expenses are repaid within seven days.\n",
             None),
        page(7,
             "## **Appendix A – Summary of Timelines (in Days)**\n\nIntro sentence.\n\n"
             "|**Policy ID**|**Policy**|**Timeline**|**Days**|**Type**|\n|---|---|---|---|---|\n"
             "|POL-HR-001|Leave Policy|The maximum time to apply for leave|7|Calendar|\n"
             "|POL-HR-001|Leave Policy|The time for approval of leave|1|Working|\n"
             "|POL-FIN-002|Expense Policy|The time to repay a claim|7|Calendar|\n\n"
             "## **Appendix B – Glossary of Terms**\n\n"
             "**Leave year:** The leave year runs from 1 January to 31 December. "
             "**Notice period:** The notice period is 30 calendar days.\n",
             None),
        page(8,
             "## **Appendix C – Key Contacts**\n\n"
             "|**Team**|**Use this contact for**|**Email**|**Extension**|\n|---|---|---|---|\n"
             "|HR Helpdesk|Leave and policy questions|hr@acme.example|4000|\n",
             None),
    ]

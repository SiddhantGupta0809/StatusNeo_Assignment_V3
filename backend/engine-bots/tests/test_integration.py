"""End to end against the real database and providers. Skipped unless everything is configured."""
import os

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not all(os.getenv(k) for k in ("DATABASE_URL", "OPENAI_API_KEY", "GROQ_API_KEY")),
        reason="needs DATABASE_URL, OPENAI_API_KEY and GROQ_API_KEY (and an ingested handbook)",
    ),
]


def test_a_real_question_end_to_end():
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert client.get("/health").json()["status"] == "ok"
        res = client.post("/rag/company_hr_policy/ask",
                          json={"message": "What is the notice period?", "history": []})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["refused"] is False and body["content"]
        assert body["citations"] and body["citations"][0]["page"]
        assert "30" in body["content"] or "60" in body["content"] or "90" in body["content"]

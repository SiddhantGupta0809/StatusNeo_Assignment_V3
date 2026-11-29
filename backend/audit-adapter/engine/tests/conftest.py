"""Shared fixtures. Nothing here needs a network or a secret: targets are httpx.MockTransport handlers."""
from __future__ import annotations

import shutil
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from app.main import create_app
from core.config import load_adapter
from tests.mocks import ENV

EXAMPLES = Path(__file__).resolve().parent.parent / "adapters" / "_examples"


def copy_examples(tmp_path: Path, *names: str) -> Path:
    root = tmp_path / "adapters"
    root.mkdir(exist_ok=True)
    for name in names:
        shutil.copytree(EXAMPLES / name, root / name, dirs_exist_ok=True)
    return root


def write_adapter(tmp_path: Path, spec: dict, slug: str = "t") -> Path:
    """Write a config.yaml for a test adapter and return its folder."""
    folder = tmp_path / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.yaml").write_text(yaml.safe_dump({"slug": slug, "display_name": "Test", **spec}), encoding="utf-8")
    return folder


BASE = {"upstream": {"url": "https://t.test/ask", "body": {"q": "{{message}}"}}, "response": {"content": "answer"}}


def adapter(tmp_path: Path, response: dict | None = None, upstream: dict | None = None, env: dict | None = None, **extra):
    spec = {"upstream": {**BASE["upstream"], **(upstream or {})}, "response": {**BASE["response"], **(response or {})}, **extra}
    return load_adapter(write_adapter(tmp_path, spec), ENV if env is None else env)


@pytest.fixture
def make_client(tmp_path):
    """make_client("dify_chatbot", ...) -> a TestClient for an app serving those example adapters against fake targets."""
    opened = []

    def build(*names: str, handler=None, env=None):
        from tests.mocks import route

        app = create_app(adapters_root=copy_examples(tmp_path, *names), env=ENV if env is None else env, transport=httpx.MockTransport(handler or route))
        c = TestClient(app, raise_server_exceptions=False)
        c.__enter__()
        opened.append(c)
        return c

    yield build
    for c in opened:
        c.__exit__(None, None, None)

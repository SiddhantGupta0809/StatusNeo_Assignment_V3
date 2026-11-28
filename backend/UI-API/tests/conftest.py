"""
Tests run against an in-memory SQLite database that mirrors the registry tables, so they need
no Supabase connection. A tiny `pg_extension` table stands in for Postgres' catalog so the real
health-check SQL runs unchanged.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import StaticPool, create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db import get_sessionmaker
from app.main import create_app
from app.models import Base, Bot, BotType


@pytest.fixture
def factory():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    with maker() as s:
        s.execute(text("create table pg_extension (extname text, extversion text)"))
        s.execute(text("insert into pg_extension values ('vector', '0.8.0')"))
        rag = BotType(bot_type_id=1, code="rag", type_name="RAG", description="RAG bots")
        conv = BotType(bot_type_id=2, code="conversational", type_name="Conversational", description=None)
        clf = BotType(bot_type_id=3, code="classifier", type_name="ML Chatbot", description="ML")
        retired = BotType(bot_type_id=4, code="retired", type_name="Retired", is_active=False)
        s.add_all([rag, conv, clf, retired])
        s.add_all([
            Bot(bot_id=1, bot_type_id=1, bot_name="HR_Policy_Rag_bot", description="HR", bot_url="https://placeholder.invalid/rag/hr-policy/ask"),
            Bot(bot_id=2, bot_type_id=1, bot_name="Support_Docs_Rag_bot", description="Support", bot_url="https://placeholder.invalid/rag/support-docs/ask"),
            Bot(bot_id=3, bot_type_id=2, bot_name="HR_Helper_Conversational_bot", description="Helper", bot_url="https://placeholder.invalid/chat/hr-helper/messages"),
            Bot(bot_id=4, bot_type_id=2, bot_name="Onboarding_Coach_Conversational_bot", description="Coach", bot_url=None),
            Bot(bot_id=5, bot_type_id=3, bot_name="Doc_Type_Classifier_ML_bot", description="Docs", bot_url="https://placeholder.invalid/classify/doc-type/predict"),
            Bot(bot_id=6, bot_type_id=3, bot_name="Legacy_Sorter_ML_bot", description="Legacy", bot_url="https://placeholder.invalid/classify/legacy-sorter/predict"),
            Bot(bot_id=7, bot_type_id=1, bot_name="Inactive_Rag_bot", is_active=False),
            Bot(bot_id=8, bot_type_id=4, bot_name="Bot_Of_Inactive_Type", bot_url="https://placeholder.invalid/x"),
        ])
        s.commit()
    return maker


@pytest.fixture
def client(factory):
    app = create_app()
    app.dependency_overrides[get_sessionmaker] = lambda: factory
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()

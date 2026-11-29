"""SQLAlchemy models for the bot registry. (Tables are created by db/migrations, not by the app.)"""
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, PrimaryKeyConstraint, Text, UniqueConstraint, Uuid, func, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# JSONB on Postgres, plain JSON on SQLite (used by the unit tests)
JsonType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class BotType(Base):
    __tablename__ = "bot_types"

    bot_type_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    type_name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    bots: Mapped[list["Bot"]] = relationship(back_populates="bot_type")


class Bot(Base):
    __tablename__ = "bots"

    bot_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_type_id: Mapped[int] = mapped_column(ForeignKey("bot_types.bot_type_id", ondelete="RESTRICT"), nullable=False)
    bot_name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    bot_url: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    bot_type: Mapped[BotType] = relationship(back_populates="bots")


class CheckDefinition(Base):
    """Pass/fail thresholds: the single source of truth for the UI and the Engine."""
    __tablename__ = "check_definitions"
    __table_args__ = (PrimaryKeyConstraint("bot_type_id", "check_id"),)

    bot_type_id: Mapped[int] = mapped_column(ForeignKey("bot_types.bot_type_id", ondelete="CASCADE"))
    check_id: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    comparator: Mapped[str] = mapped_column(Text, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())

    bot_type: Mapped[BotType] = relationship()


class TestSet(Base):
    __test__ = False  # not a pytest class
    __tablename__ = "test_sets"
    __table_args__ = (UniqueConstraint("bot_type_id", "name", "version"),)

    test_set_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    bot_type_id: Mapped[int] = mapped_column(ForeignKey("bot_types.bot_type_id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    checksum: Mapped[str | None] = mapped_column(Text)
    source_document: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    bot_type: Mapped[BotType] = relationship()
    cases: Mapped[list["TestCase"]] = relationship(
        back_populates="test_set", order_by="TestCase.position", cascade="all, delete-orphan"
    )


class TestCase(Base):
    __test__ = False
    __tablename__ = "test_cases"

    case_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    test_set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("test_sets.test_set_id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    origin: Mapped[str] = mapped_column(Text, nullable=False, default="human")
    reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    test_set: Mapped[TestSet] = relationship(back_populates="cases")


class Run(Base):
    __tablename__ = "runs"

    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    bot_id: Mapped[int | None] = mapped_column(ForeignKey("bots.bot_id", ondelete="SET NULL"))
    bot_name: Mapped[str] = mapped_column(Text, nullable=False)
    bot_type_id: Mapped[int] = mapped_column(ForeignKey("bot_types.bot_type_id", ondelete="RESTRICT"), nullable=False)
    test_set_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("test_sets.test_set_id", ondelete="SET NULL"))
    test_set_name: Mapped[str] = mapped_column(Text, nullable=False)
    test_set_version: Mapped[int] = mapped_column(Integer, nullable=False)
    test_set_checksum: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="queued")
    progress_current: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    progress_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outcome: Mapped[str | None] = mapped_column(Text)
    exit_code: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_sec: Mapped[int | None] = mapped_column(Integer)
    latency_p50: Mapped[int | None] = mapped_column(Integer)
    latency_p95: Mapped[int | None] = mapped_column(Integer)
    totals: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    checks: Mapped[list[Any] | None] = mapped_column(JsonType)
    judge_model: Mapped[str | None] = mapped_column(Text)
    langsmith_experiment_url: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    report: Mapped[dict[str, Any] | None] = mapped_column(JsonType)  # the classifier audit report; null for other bot types

    bot_type: Mapped[BotType] = relationship()
    case_results: Mapped[list["RunCaseResult"]] = relationship(
        back_populates="run", order_by="RunCaseResult.position", cascade="all, delete-orphan"
    )


class RunCaseResult(Base):
    __tablename__ = "run_case_results"
    __table_args__ = (PrimaryKeyConstraint("run_id", "case_id"),)

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    test_case: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    actual: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    checks: Mapped[list[Any]] = mapped_column(JsonType, nullable=False, default=list)

    run: Mapped[Run] = relationship(back_populates="case_results")

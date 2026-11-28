"""Loads and validates a bot's config.yaml. Nothing in here knows about a specific bot."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class BotConfigError(ValueError):
    """A bot's config.yaml is missing, unreadable or invalid. The message says which and why."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo in config.yaml must fail loudly


class ChunkingConfig(_Strict):
    target_tokens: int = Field(400, gt=0)
    max_tokens: int = Field(500, gt=0)
    min_tokens: int = Field(80, ge=0)
    overlap_tokens: int = Field(50, ge=0)
    tokenizer: str = "cl100k_base"

    @model_validator(mode="after")
    def _check_sizes(self) -> "ChunkingConfig":
        if not self.min_tokens <= self.target_tokens <= self.max_tokens:
            raise ValueError("chunking needs min_tokens <= target_tokens <= max_tokens")
        if self.overlap_tokens >= self.target_tokens:
            raise ValueError("chunking.overlap_tokens must be smaller than target_tokens")
        return self


class RetrievalConfig(_Strict):
    candidate_k: int = Field(20, gt=0, le=30)  # hybrid_search caps at 30
    final_k: int = Field(6, gt=0)
    min_similarity: float = Field(0.30, ge=0.0, le=1.0)
    expand_to_parent: bool = True
    max_context_tokens: int = Field(6000, gt=0)

    @model_validator(mode="after")
    def _check_k(self) -> "RetrievalConfig":
        if self.final_k > self.candidate_k:
            raise ValueError("retrieval.final_k must not be larger than candidate_k")
        return self


class GenerationConfig(_Strict):
    provider: Literal["openai", "groq"] = "openai"
    model: str = "gpt-4o-mini"
    temperature: float = Field(0.1, ge=0.0, le=2.0)
    max_tokens: int = Field(700, gt=0)


class HistoryConfig(_Strict):
    max_turns: int = Field(4, ge=0, le=20)


class CleaningConfig(_Strict):
    drop_first_page: bool = True  # the cover page
    drop_page_titles: list[str] = ["Document Control", "Table of Contents"]


class SpecialSections(_Strict):
    """Headings (case-insensitive 'contains') that get their own chunk type."""

    faq: list[str] = ["Frequently Asked Questions"]
    table_row: list[str] = ["Summary of Timelines"]
    glossary: list[str] = ["Glossary"]
    contacts: list[str] = ["Key Contacts"]


class ConversationConfig(_Strict):
    """Wording of a conversational bot. Bot-specific text lives in the bot's config.yaml, never in core/."""

    greeting_reply: str = "Hello! How can I help you?"
    out_of_scope_reply: str = "I can only help with questions about the documents I was built on. {official_channels}"
    account_specific_reply: str = "I can't see or change anyone's accounts or transactions. {official_channels}"
    advice_reply: str = "I can't give financial, legal or tax advice. {official_channels}"
    sensitive_data_notice: str = "Please do not share OTPs, PINs, passwords or card/account numbers. I have ignored what you shared."
    official_channels: str = "Please use the official website, app or your nearest branch."
    analyze_prompt_file: str = "prompts/analyze.txt"


class SearchConfig(_Strict):
    """A bot that answers from a live web search (OpenAI's built-in web_search tool) instead of a knowledge base."""

    official_domains: list[str] = ["hdfcbank.com", "hdfc.bank.in", "hdfcbankltd.com"]  # only used to LABEL a source "official"
    context_size: Literal["low", "medium", "high"] = "medium"  # more = better answers, higher cost
    max_tool_calls: int = Field(2, ge=1, le=5)  # hard cap on searches per answer (cost control)
    country: str = Field("IN", min_length=2, max_length=2)  # approximate user location, for relevant results


class BotConfig(_Strict):
    kb_slug: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    display_name: str
    document_title: str = ""  # RAG bots (shown in citations); a web-search bot has no documents
    document_file: str | None = None  # file name shown in citations; defaults to document_title
    bot_name: str | None = None  # row in the bots table; defaults to the first bot linked to the KB
    embedding_model: str = "text-embedding-3-small"
    embedding_dims: int = 1536
    refusal_message: str = "I couldn't find this in the handbook. Please contact the HR team."
    chunking: ChunkingConfig = ChunkingConfig()
    retrieval: RetrievalConfig = RetrievalConfig()
    generation: GenerationConfig = GenerationConfig()
    history: HistoryConfig = HistoryConfig()
    cleaning: CleaningConfig = CleaningConfig()
    special_sections: SpecialSections = SpecialSections()
    system_prompt_file: str = "prompts/system.txt"
    conversation: ConversationConfig | None = None  # set for conversational bots
    search: SearchConfig | None = None  # set for web-search bots: no knowledge base, no retrieval

    # filled in by load_bot_config, not by the YAML
    bot_dir: Path = Path(".")
    system_prompt: str = ""
    analyze_prompt: str = ""

    def chunking_snapshot(self) -> dict:
        """The settings stored in knowledge_bases.chunking_config / ingestion_runs."""
        return {
            **self.chunking.model_dump(),
            "special_sections": self.special_sections.model_dump(),
            "cleaning": self.cleaning.model_dump(),
        }


def load_bot_config(bot_dir: Path | str) -> BotConfig:
    bot_dir = Path(bot_dir)
    path = bot_dir / "config.yaml"
    if not path.is_file():
        raise BotConfigError(f"{path}: config.yaml not found")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise BotConfigError(f"{path}: not valid YAML ({exc})") from exc
    if not isinstance(raw, dict):
        raise BotConfigError(f"{path}: the top level must be a mapping of settings")

    try:
        cfg = BotConfig(**raw)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}" for e in exc.errors()
        )
        raise BotConfigError(f"{path}: invalid config - {problems}") from exc

    if cfg.kb_slug != bot_dir.name:
        raise BotConfigError(
            f"{path}: kb_slug '{cfg.kb_slug}' must match the folder name '{bot_dir.name}'"
        )
    prompt_path = bot_dir / cfg.system_prompt_file
    if not prompt_path.is_file():
        raise BotConfigError(f"{path}: system prompt file '{cfg.system_prompt_file}' not found")

    cfg.bot_dir = bot_dir
    cfg.system_prompt = prompt_path.read_text(encoding="utf-8").strip()
    if cfg.conversation:
        analyze_path = bot_dir / cfg.conversation.analyze_prompt_file
        if not analyze_path.is_file():
            raise BotConfigError(f"{path}: analysis prompt file '{cfg.conversation.analyze_prompt_file}' not found")
        cfg.analyze_prompt = analyze_path.read_text(encoding="utf-8").strip()
    return cfg


def discover_bots(rag_root: Path | str) -> dict[str, BotConfig]:
    """Find every bot by scanning <rag_root>/*/config.yaml. Adding a folder adds a bot."""
    rag_root = Path(rag_root)
    bots: dict[str, BotConfig] = {}
    if not rag_root.is_dir():
        return bots
    for cfg_path in sorted(rag_root.glob("*/config.yaml")):
        cfg = load_bot_config(cfg_path.parent)
        if cfg.kb_slug in bots:
            raise BotConfigError(f"duplicate kb_slug '{cfg.kb_slug}' in {cfg_path.parent}")
        bots[cfg.kb_slug] = cfg
    return bots

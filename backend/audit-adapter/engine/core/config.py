"""Loads and validates an adapter's config.yaml. Strict: an unknown key, a bad path, an unknown template variable or an unset environment
variable fails the deploy with a clear message (never a silent default). Secrets are never in a config: they are {{env.NAME}} references."""
from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path
from types import ModuleType
from typing import Any, Literal, Mapping

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, model_validator

from core import paths, templating

ITEM_FIELDS = {
    "citations": {"document", "page", "policyId", "section", "chunkId", "score"},
    "retrieved": {"chunkId", "page", "pageEnd", "similarity", "sectionPath", "text"},
    "context": {"chunkId", "document", "page", "policyId", "section", "text"},
}


class AdapterConfigError(ValueError):
    """An adapter's config.yaml (or hook.py) is missing, unreadable or invalid. The message says which and why."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class AuthConfig(_Strict):
    header: str = Field(min_length=1)
    value: str = Field(min_length=1)  # normally "Bearer {{env.NAME}}"


class RetryConfig(_Strict):
    statuses: list[int] = []  # for example [429, 503]; empty = never retry
    attempts: int = Field(3, ge=1, le=5)
    backoff_s: float = Field(1.0, ge=0, le=10)  # doubles after every attempt


class UpstreamConfig(_Strict):
    url: str = Field(min_length=1)
    method: Literal["GET", "POST"] = "POST"
    headers: dict[str, str] = {}
    auth: AuthConfig | None = None
    query: dict[str, Any] = {}
    body: Any = None
    timeout_s: float = Field(55.0, gt=0, le=55)  # the audit app waits 60 s for a bot
    retry: RetryConfig = RetryConfig()
    error_code_path: str | None = None  # a short code in the target's ERROR body (for example "code"); only the code is ever shown


class HistoryConfig(_Strict):
    max_turns: int = Field(20, ge=0, le=20)  # most recent messages kept
    role_map: dict[str, str] = {}  # for example {assistant: ai}
    role_key: str = "role"
    content_key: str = "content"
    user_label: str = "User"  # used by {{history_text}}
    assistant_label: str = "Assistant"


class SessionConfig(_Strict):
    create: UpstreamConfig  # a call made before every question; its reply holds the session id
    id_path: str


class FieldSpec(_Strict):
    path: str | list[str] | None = None
    const: Any = None
    default: Any = None

    @model_validator(mode="after")
    def _one_source(self) -> "FieldSpec":
        if (self.path is None) == ("const" not in self.model_fields_set):
            raise ValueError("a field needs exactly one of: path, const")
        return self


class ItemMap(_Strict):
    source: str | None = Field(None, alias="from")  # path of the list; defaults to response.evidence_list
    fields: dict[str, str | FieldSpec]


class RefusalRule(_Strict):
    starts_with: list[str] | None = None
    matches: str | None = None
    path: str | None = None
    equals: Any = None
    truthy: bool | None = None
    empty: str | None = None
    min_best_score: float | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> "RefusalRule":
        kinds = [self.starts_with is not None, self.matches is not None, self.path is not None, self.empty is not None, self.min_best_score is not None]
        if sum(kinds) != 1:
            raise ValueError("a refusal rule needs exactly one of: starts_with, matches, path (with equals or truthy), empty, min_best_score")
        if self.path is not None and ("equals" in self.model_fields_set) == (self.truthy is not None):
            raise ValueError("a 'path' rule needs exactly one of: equals, truthy")
        return self


class PageFromText(_Strict):
    regex: str  # HEURISTIC: the first match of group 1 in the passage text becomes the page when the target gives none
    text_path: str = "content"  # relative to each list element


class ResponseConfig(_Strict):
    content: str | list[str]
    refusal: list[RefusalRule] = []
    evidence_list: str | None = None
    citations: ItemMap | None = None
    retrieved: ItemMap | None = None
    context: ItemMap | None = None
    page_from_text: PageFromText | None = None


class AdapterConfig(_Strict):
    slug: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    display_name: str = Field(min_length=1)
    upstream: UpstreamConfig
    history: HistoryConfig = HistoryConfig()
    session: SessionConfig | None = None
    response: ResponseConfig

    # set by load_adapter, never by the YAML (private attributes are not settings)
    _dir: Path = PrivateAttr(default=Path("."))
    _hook: Any = PrivateAttr(default=None)

    @property
    def adapter_dir(self) -> Path:
        return self._dir

    @property
    def hook(self) -> ModuleType | None:
        return self._hook

    def attach(self, folder: Path, hook: ModuleType | None) -> None:
        self._dir, self._hook = folder, hook

    def has_evidence(self, kind: str) -> bool:
        item = getattr(self.response, kind)
        return item is not None and (item.source or self.response.evidence_list) is not None


def _check_paths(cfg: AdapterConfig) -> list[str]:
    bad: list[str] = []

    def chk(label: str, p: str | list[str] | None) -> None:
        for one in ([] if p is None else [p] if isinstance(p, str) else p):
            try:
                paths.parse(one)
            except paths.PathError as exc:
                bad.append(f"{label}: {exc}")

    r = cfg.response
    chk("response.content", r.content)
    chk("response.evidence_list", r.evidence_list)
    chk("upstream.error_code_path", cfg.upstream.error_code_path)
    if cfg.session:
        chk("session.id_path", cfg.session.id_path)
    for rule in r.refusal:
        chk("refusal path", rule.path)
        chk("refusal empty", rule.empty)
    if r.page_from_text:
        chk("page_from_text.text_path", r.page_from_text.text_path)
        try:
            re.compile(r.page_from_text.regex)
        except re.error as exc:
            bad.append(f"response.page_from_text.regex is not a valid regular expression ({exc})")
    for kind in ITEM_FIELDS:
        item = getattr(r, kind)
        if item is None:
            continue
        chk(f"response.{kind}.from", item.source)
        if (item.source or r.evidence_list) is None:
            bad.append(f"response.{kind} has no list: set response.evidence_list or response.{kind}.from")
        unknown = sorted(set(item.fields) - ITEM_FIELDS[kind])
        if unknown:
            bad.append(f"response.{kind}.fields has unknown field(s) {', '.join(unknown)} (allowed: {', '.join(sorted(ITEM_FIELDS[kind]))})")
        if kind in ("retrieved", "context") and "text" not in item.fields:
            bad.append(f"response.{kind}.fields must map 'text' (the passage text)")
        for name, spec in item.fields.items():
            if isinstance(spec, str):
                if spec != "$index":
                    chk(f"response.{kind}.fields.{name}", spec)
            elif spec.path is not None:
                chk(f"response.{kind}.fields.{name}", spec.path)
        if kind == "citations" and "document" not in item.fields:
            bad.append("response.citations.fields must map 'document'")
        if kind == "context" and "document" not in item.fields:
            bad.append("response.context.fields must map 'document'")
    for rule in r.refusal:
        if rule.matches is not None:
            try:
                re.compile(rule.matches)
            except re.error as exc:
                bad.append(f"refusal 'matches' is not a valid regular expression ({exc})")
        if rule.min_best_score is not None and r.retrieved is None and r.citations is None:
            bad.append("a min_best_score refusal rule needs response.retrieved or response.citations to be mapped")
    return bad


def _check_templates(cfg: AdapterConfig, env: Mapping[str, str]) -> list[str]:
    bad: list[str] = []
    up = cfg.upstream
    parts: list[tuple[str, Any, bool, bool]] = [("upstream.url", up.url, True, False), ("upstream.headers", up.headers, True, False),
                                                ("upstream.query", up.query, True, False), ("upstream.body", up.body, True, False)]
    if up.auth:
        parts.append(("upstream.auth", [up.auth.header, up.auth.value], True, False))
    for label, template, _, _ in parts:
        bad += [f"{label}: {p}" for p in templating.problems(template, env=env, allow_session=cfg.session is not None)]
    if cfg.session:
        s = cfg.session.create
        for label, template in (("session.create.url", s.url), ("session.create.headers", s.headers), ("session.create.query", s.query), ("session.create.body", s.body)):
            bad += [f"{label}: {p}" for p in templating.problems(template, env=env, allow_session=False)]
        if s.auth:
            bad += [f"session.create.auth: {p}" for p in templating.problems([s.auth.header, s.auth.value], env=env, allow_session=False)]
    if cfg.upstream.method == "GET" and up.body is not None:
        bad.append("upstream.body is not allowed with method GET (use upstream.query)")
    return bad


def _load_hook(folder: Path) -> ModuleType | None:
    hook = folder / "hook.py"
    if not hook.is_file():
        return None
    if hook.resolve().parent != folder.resolve():  # only a file inside the adapter's own folder, never a path from anywhere else
        raise AdapterConfigError(f"{hook}: the hook must live directly inside the adapter folder")
    spec = importlib.util.spec_from_file_location(f"adapter_hook_{folder.name}", hook)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    try:
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    except Exception as exc:  # noqa: BLE001
        raise AdapterConfigError(f"{hook}: could not be loaded ({type(exc).__name__}: {str(exc)[:200]})") from exc
    if not any(callable(getattr(module, n, None)) for n in ("build_request", "parse_response")):
        raise AdapterConfigError(f"{hook}: define build_request(message, history, ctx) and/or parse_response(body, ctx)")
    return module


def load_adapter(folder: Path | str, env: Mapping[str, str] | None = None) -> AdapterConfig:
    folder = Path(folder)
    env = os.environ if env is None else env
    path = folder / "config.yaml"
    if not path.is_file():
        raise AdapterConfigError(f"{path}: config.yaml not found")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise AdapterConfigError(f"{path}: not valid YAML ({exc})") from exc
    if not isinstance(raw, dict):
        raise AdapterConfigError(f"{path}: the top level must be a mapping of settings")
    try:
        cfg = AdapterConfig(**raw)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}" for e in exc.errors())
        raise AdapterConfigError(f"{path}: invalid config - {problems}") from exc
    if cfg.slug != folder.name:
        raise AdapterConfigError(f"{path}: slug '{cfg.slug}' must match the folder name '{folder.name}'")
    bad = _check_paths(cfg) + _check_templates(cfg, env)
    if bad:
        raise AdapterConfigError(f"{path}: invalid config - " + "; ".join(bad))
    cfg.attach(folder, _load_hook(folder))
    return cfg


def discover_adapters(root: Path | str, env: Mapping[str, str] | None = None) -> dict[str, AdapterConfig]:
    """Every <root>/<slug>/config.yaml. Adding a folder adds an adapter; an invalid one fails the deploy."""
    root = Path(root)
    found: dict[str, AdapterConfig] = {}
    if not root.is_dir():
        return found
    for cfg_path in sorted(root.glob("*/config.yaml")):
        cfg = load_adapter(cfg_path.parent, env)
        found[cfg.slug] = cfg
    return found

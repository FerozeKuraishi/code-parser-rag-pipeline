"""Validated, project-relative configuration. Local worker draft, reviewed and corrected."""

import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SettingsModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_default=True, hide_input_in_errors=True)


class Store(SettingsModel):
    kind: Literal["fs", "s3"] = "fs"
    root: Path = Path("./data")
    bucket: str | None = None
    endpoint_url: str | None = None

    @model_validator(mode="after")
    def require_bucket(self):
        if self.kind == "s3" and not self.bucket:
            raise ValueError("S3 storage requires a bucket")
        return self


class EmbedModel(SettingsModel):
    provider: Literal["ollama", "bedrock"]
    dims: Literal[1024] = 1024
    max_tokens: int = Field(default=8192, gt=0)
    query_instruction: str | None = None
    model_id: str | None = None
    enabled: bool = True

    @model_validator(mode="after")
    def require_model_id(self):
        if self.provider == "bedrock" and not self.model_id:
            raise ValueError("Bedrock embedding requires model_id")
        return self


class Embed(SettingsModel):
    active: str = Field(min_length=1)
    models: dict[str, EmbedModel]

    @model_validator(mode="after")
    def active_model_is_enabled(self):
        if self.active not in self.models or not self.models[self.active].enabled:
            raise ValueError("Active embedding model must be configured and enabled")
        return self


class Generate(SettingsModel):
    summaries_enabled: bool = False
    prompt_version: str = "summary-v1"
    provider: Literal["ollama"] = "ollama"
    model: str = Field(min_length=1)
    num_ctx: int = Field(default=8192, gt=0)
    temperature: float = Field(default=0.1, ge=0, le=2)


class Rerank(SettingsModel):
    enabled: bool = False
    model: str = "BAAI/bge-reranker-v2-m3"
    top_n: int = Field(default=40, gt=0, le=100)
    local_path: Path | None = None
    device: Literal["cpu", "cuda", "auto"] = "cpu"
    max_length: int = Field(default=1024, gt=0, le=8192)


class Chunking(SettingsModel):
    target_min: int = Field(default=200, gt=0)
    target_max: int = Field(default=800, gt=0)
    hard_max: int = Field(default=1500, gt=0)
    summary_min_tokens: int = Field(default=300, gt=0)

    @model_validator(mode="after")
    def ordered_budgets(self):
        if not self.target_min <= self.target_max <= self.hard_max:
            raise ValueError("Require target_min <= target_max <= hard_max")
        return self


class Search(SettingsModel):
    include_summaries: bool = False
    keyword_gate: Literal["always", "exact_symbol"] = "exact_symbol"
    k_vector: int = Field(default=50, gt=0)
    k_keyword: int = Field(default=50, gt=0)
    rrf_k: int = Field(default=60, gt=0)
    keyword_weight: float = Field(default=1.0, gt=0, le=1)
    final_k: int = Field(default=12, gt=0)
    graph_hops: int = Field(default=2, ge=0)


class Sync(SettingsModel):
    poll_seconds: int = Field(default=60, gt=0)
    batch_threshold: int = Field(default=5000, gt=0)
    retire_purge_days: int = Field(default=30, gt=0)


class ACL(SettingsModel):
    default_groups: list[str] = Field(default_factory=lambda: ["public"])

    @field_validator("default_groups")
    @classmethod
    def nonempty_groups(cls, groups):
        if not groups or any(not group.strip() or "," in group for group in groups):
            raise ValueError("ACL requires nonempty group names without commas")
        return groups


class Config(SettingsModel):
    db_url: str = Field(repr=False)
    reader_db_url: str = Field(repr=False)
    ollama_url: str = "http://localhost:11434"
    gitleaks_path: str = Field(default="gitleaks", min_length=1)
    store: Store = Field(default_factory=Store)
    embed: Embed
    generate: Generate
    rerank: Rerank = Field(default_factory=Rerank)
    chunking: Chunking = Field(default_factory=Chunking)
    search: Search = Field(default_factory=Search)
    sync: Sync = Field(default_factory=Sync)
    acl: ACL = Field(default_factory=ACL)
    project_root: Path = Field(default_factory=Path.cwd, exclude=True)

    @field_validator("db_url", "reader_db_url")
    @classmethod
    def postgres_url(cls, value):
        if not value.startswith(("postgresql://", "postgres://")):
            raise ValueError("A PostgreSQL URL is required")
        return value

    @field_validator("ollama_url")
    @classmethod
    def local_service_url(cls, value):
        try:
            url = urlsplit(value)
            valid = (
                url.scheme in ("http", "https")
                and url.hostname
                and not url.username
                and not url.password
                and not url.query
                and not url.fragment
            )
            _ = url.port
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("Ollama requires an HTTP URL without credentials, query or fragment")
        return value.rstrip("/")


def load_config(path: Path) -> Config:
    """Load YAML, then .env, then process overrides, without mutating the environment."""
    path = path.resolve()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        raise ValueError("Invalid YAML configuration") from None
    if not isinstance(raw, dict):
        raise ValueError("Configuration must be a YAML mapping")
    project_root = path.parent.parent
    dot_env = dotenv_values(project_root / ".env", interpolate=False)
    for env_key, field in {
        "KB_DB_URL": "db_url",
        "KB_READER_DB_URL": "reader_db_url",
        "KB_OLLAMA_URL": "ollama_url",
        "KB_GITLEAKS_PATH": "gitleaks_path",
    }.items():
        if env_key in os.environ:
            raw[field] = os.environ[env_key]
        elif env_key in dot_env:
            raw[field] = dot_env[env_key]
    data_root = os.environ.get("KB_DATA_ROOT", dot_env.get("KB_DATA_ROOT"))
    if data_root is not None:
        raw["store"] = {**raw.get("store", {}), "root": data_root}
    raw["project_root"] = project_root
    cfg = Config.model_validate(raw)
    if not cfg.store.root.is_absolute():
        cfg.store.root = (project_root / cfg.store.root).resolve()
    if "/" in cfg.gitleaks_path or "\\" in cfg.gitleaks_path:
        scanner = Path(cfg.gitleaks_path)
        if not scanner.is_absolute():
            cfg.gitleaks_path = str((project_root / scanner).resolve())
    return cfg

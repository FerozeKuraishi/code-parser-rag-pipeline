"""Records shared by deterministic parsing, staged files, and database loading."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Chunk(BaseModel):
    chunk_id: str
    nkey: str
    source_type: str = "code"
    artifact_kind: str
    layer: int = 1
    repo: str
    path: str
    commit_sha: str
    symbol: str
    parent_id: str | None = None
    part: int = 1
    start_line: int
    end_line: int
    acl_groups: list[str] = Field(default_factory=lambda: ["public"])
    content: str
    embed_text: str
    lexical_text: str
    content_hash: str
    chunker_version: int = 1
    generator_model: str | None = None
    prompt_version: str | None = None
    generated_at: datetime | None = None
    status: str | None = None  # layer 4: verified|stale, derived from citation hashes
    domain: str | None = None  # business domain of layer 3-4 context items
    vendor_id: str | None = None  # vendor docs and integration registry entries
    reviewed_by: str | None = None  # layer 4: author of the merge that verified it
    reviewed_at: datetime | None = None

    @property
    def citation(self) -> str:
        return f"{self.repo}@{self.commit_sha}:{self.path}#L{self.start_line}-L{self.end_line}"


class Edge(BaseModel):
    src_key: str
    rel: str
    dst_key: str
    repo: str
    path: str


@dataclass(frozen=True)
class IngestResult:
    repo: str
    commit_sha: str
    files: int
    chunks: int
    embedded: int
    reused: int
    retired: int
    mode: str = "ingest"
    embedded_source: int = 0
    embedded_summary: int = 0


class SummaryAttachment(BaseModel):
    content: str
    layer: Literal[2] = 2
    generator_model: str | None = None
    prompt_version: str | None = None


class SearchHit(BaseModel):
    chunk_id: str | None = None
    nkey: str
    citation: str
    content: str
    score: float
    layer: Literal[1, 2, 3, 4]
    summary: SummaryAttachment | None = None

"""MCP stdio server (`kb serve-mcp`): six read-only tools over the reader role.

Caller groups are fixed by the server (KB_GROUPS); no tool argument can widen them. Every lookup
runs as kb_reader under row-level security, so missing and unauthorized keys look the same.
stdout carries only the protocol. Logs go to stderr and never include source text, queries or
connection details.
"""

import logging
from collections.abc import Callable
from functools import wraps
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field, ValidationError

from kb.retrieve import symbols
from kb.retrieve.graph import grouped_dependents
from kb.retrieve.hybrid import search_code as run_search

LOG = logging.getLogger("kb.mcp")
TOOLS = (
    "search_code",
    "get_symbol",
    "find_dependents",
    "get_api_contract",
    "get_vendor_integration",
    "get_business_context",
)
READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
SourceType = Literal[
    "code", "api", "event", "db", "plsql", "iac", "config", "doc", "vendor", "context", "change"
]
LABELS = {1: "extracted", 2: "inferred", 3: "draft", 4: "verified"}
INSTRUCTIONS = """Code knowledge base for indexed repositories (Java, Python, Kotlin,
TypeScript/Angular, JavaScript, HTML, OpenAPI, SQL, SQLite, PL/SQL, Terraform, configuration
and docs). Cite every claim with the `citation` field (repo@commit:path#Lstart-Lend). `label`
says how much to trust content: extracted (source), inferred (generated summary), draft
(unreviewed), verified (reviewed). Natural keys look like java:pkg.Class#method(Type),
py:pkg.Class.method, kt:path#Class.method(Type), ts:path#Class.member, js:path#fn,
api:GET /path/{id}, table:SCHEMA.NAME. Use search_code to find code, get_symbol to read a unit,
find_dependents for impact, and get_api_contract to connect an endpoint to its clients."""
INSTRUCTIONS += """ For vendor integration questions, call get_vendor_integration first. Use its
pinned vendor docs for API request fields and remote error codes, and its adapter link for local
implementation. Local argument validation alone does not establish the vendor's API errors."""


class Hit(BaseModel):
    nkey: str
    citation: str
    layer: int
    label: str
    score: float
    content: str
    inferred_summary: str | None = None


class SearchResult(BaseModel):
    query: str
    hits: list[Hit]


class Dependent(BaseModel):
    nkey: str
    citation: str
    depth: int
    source_type: str
    artifact_kind: str


class Dependents(BaseModel):
    nkey: str
    by_relationship: dict[str, list[Dependent]]


def _guarded(name: str, fn: Callable) -> Callable:
    """Turn failures into sanitized tool errors; log only the exception type."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValidationError:
            # Pydantic renderings can echo inputs or rows; never forward them.
            LOG.warning("%s rejected malformed data", name)
            raise ToolError("Knowledge base lookup failed; check the server logs.") from None
        except ValueError as exc:
            # kb raises ValueError only with fixed validation messages.
            raise ToolError(str(exc)) from None
        except Exception as exc:
            LOG.warning("%s failed (%s)", name, type(exc).__name__)
            raise ToolError("Knowledge base lookup failed; check the server logs.") from None

    return wrapper


def build_server(config, groups: list[str], *, embedder=None) -> MCPServer:
    """Create the server for fixed caller groups (from KB_GROUPS, never from tool input)."""
    groups = list(groups)
    if not groups or any(not group.strip() or "," in group for group in groups):
        raise ValueError("The MCP server requires explicit valid caller groups")
    server = MCPServer("kb", instructions=INSTRUCTIONS, version="0.1.0", log_level="WARNING")

    def tool(fn):
        server.add_tool(_guarded(fn.__name__, fn), annotations=READ_ONLY)
        return fn

    @tool
    def search_code(
        query: Annotated[str, Field(min_length=1, max_length=2000)],
        source_types: list[SourceType] | None = None,
        repo: Annotated[str | None, Field(max_length=100)] = None,
        k: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> SearchResult:
        """Hybrid (vector + keyword) code search. Returns ranked units with citation, layer
        and score. Filter with source_types, e.g. ["code"] for implementation only."""
        hits = run_search(
            config,
            query,
            groups=groups,
            mode="hybrid",
            repo=repo,
            k=k,
            embedder=embedder,
            source_types=source_types,
        )
        return SearchResult(
            query=query,
            hits=[
                Hit(
                    nkey=hit.nkey,
                    citation=hit.citation,
                    layer=hit.layer,
                    label=LABELS.get(hit.layer, "extracted"),
                    score=hit.score,
                    content=hit.content,
                    inferred_summary=hit.summary.content if hit.summary else None,
                )
                for hit in hits
            ],
        )

    @tool
    def get_symbol(nkey: Annotated[str, Field(min_length=1, max_length=1000)]) -> symbols.Symbol:
        """All parts of one unit by natural key, with its parent outline and inferred summary."""
        return symbols.get_symbol(config, nkey, groups=groups)

    @tool
    def find_dependents(
        nkey: Annotated[str, Field(min_length=1, max_length=1000)],
        hops: Annotated[int, Field(ge=1, le=8)] = 4,
        rels: Annotated[list[str] | None, Field(max_length=30)] = None,
    ) -> Dependents:
        """What a change to nkey affects, grouped by relationship (reads, calls, uses_type,
        exposes, calls_api, ...). Use hops up to 8 for cross-language paths."""
        grouped = grouped_dependents(config, nkey, groups=groups, hops=hops, rels=rels, limit=500)
        return Dependents(
            nkey=nkey,
            by_relationship={
                rel: [Dependent.model_validate(hit) for hit in hits]
                for rel, hits in sorted(grouped.items())
            },
        )

    @tool
    def get_api_contract(
        method: Annotated[str, Field(min_length=3, max_length=7)],
        path: Annotated[str, Field(min_length=1, max_length=500)],
    ) -> symbols.ApiContract:
        """An API operation by method and path (contract or client-visible URL; parameter names
        may differ), the controller that exposes it and the clients that call it."""
        return symbols.get_api_contract(config, method, path, groups=groups)

    @tool
    def get_vendor_integration(
        vendor: Annotated[str, Field(min_length=1, max_length=100)],
    ) -> symbols.VendorIntegration:
        """Start here for vendor API questions: pinned-version request/error-code docs, registry
        entry, adapter code and network path. Read the docs for remote API error codes."""
        return symbols.get_vendor_integration(config, vendor, groups=groups)

    @tool
    def get_business_context(
        domain: Annotated[str, Field(min_length=1, max_length=200)],
        query: Annotated[str | None, Field(max_length=500)] = None,
    ) -> symbols.BusinessContext:
        """Business rules for a domain: verified items first, drafts labelled, with citations."""
        return symbols.get_business_context(config, domain, query, groups=groups)

    return server

"""MCP server contract: six read-only tools, server-owned groups, RLS, citations, clean stdio."""

import os
import shutil
import sys
from pathlib import Path
from urllib.parse import quote

import anyio
import psycopg
import pytest
from mcp.client.client import Client
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.mcp_server import TOOLS, build_server

pytestmark = pytest.mark.integration
FIXTURES = Path(__file__).parents[1] / "fixtures"
CONTROLLER = "java:demo.OwnerRestController#getOwner(Integer)"
SERVICE = "ts:frontend/src/app/owners/owner.service.ts#OwnerService.getOwnerById"


@pytest.fixture
def indexed(pipeline):  # noqa: F811
    cfg, source, git, repo = pipeline
    cfg.generate.summaries_enabled = False
    (repo / "src").mkdir()
    for name in (
        "Owner",
        "OwnerRepository",
        "AuditedOwnerRepository",
        "OwnerService",
        "OwnerRules",
    ):
        shutil.copyfile(FIXTURES / "graph" / f"{name}.java", repo / "src" / f"{name}.java")
    backend = FIXTURES / "impact_real/backend"
    shutil.copyfile(backend / "OwnerRestController.java", repo / "src/OwnerRestController.java")
    shutil.copyfile(backend / "openapi.yml", repo / "openapi.yml")
    shutil.copytree(FIXTURES / "impact_real/frontend", repo / "frontend")
    (repo / "db").mkdir()
    shutil.copyfile(FIXTURES / "sql/schema.sql", repo / "db/schema.sql")
    git("add", ".")
    git("commit", "-m", "mcp corpus")
    result = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    with psycopg.connect(cfg.db_url) as conn:  # Layer 3/4 items arrive with M7; seed two here.
        for item, layer, status, text in (
            ("ctx-verified", 4, "verified", "Owners are found by id."),
            ("ctx-draft", 3, "draft", "Owner lookups appear to be cached."),
        ):
            conn.execute(
                """INSERT INTO kb_chunk
                (chunk_id,nkey,source_type,artifact_kind,layer,status,repo,path,commit_sha,symbol,
                 start_line,end_line,domain,acl_groups,content,embed_text,lexical_text,
                 content_hash,chunker_version)
                VALUES (%s,%s,'context','business_rule',%s,%s,'fixture',%s,%s,%s,1,3,'owners',
                        ARRAY['team'],%s,%s,%s,decode('03','hex'),1)""",
                (
                    item,
                    f"context:{item}",
                    layer,
                    status,
                    f"domains/owners/{item}.md",
                    result.commit_sha,
                    item,
                    text,
                    text,
                    text,
                ),
            )
            conn.execute(
                "INSERT INTO kb_citation(item_id,nkey,cited_commit,cited_hash) "
                "VALUES (%s,%s,%s,decode('04','hex'))",
                (item, CONTROLLER, result.commit_sha),
            )
    return cfg, result


class QueryVector:
    def embed_query(self, query):
        return [1.0] + [0.0] * 1023


def call(server, name, arguments):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(name, arguments)

    return anyio.run(run)


def listed(server):
    async def run():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    return anyio.run(run)


def test_six_read_only_tools_without_caller_controlled_groups(indexed):
    cfg, _ = indexed
    tools = {tool.name: tool for tool in listed(build_server(cfg, ["team"]))}
    assert (
        set(tools)
        == set(TOOLS)
        == {
            "search_code",
            "get_symbol",
            "find_dependents",
            "get_api_contract",
            "get_vendor_integration",
            "get_business_context",
        }
    )
    for tool in tools.values():
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert not {"groups", "group", "acl_groups"} & set(tool.input_schema["properties"])
        assert tool.output_schema is not None and tool.description


def test_search_code_cites_labels_and_filters_source_types(indexed):
    cfg, result = indexed
    server = build_server(cfg, ["team"], embedder=QueryVector())
    found = call(server, "search_code", {"query": "owner", "source_types": ["api"], "k": 5})
    assert not found.is_error
    hits = found.structured_content["hits"]
    assert hits and all(hit["nkey"].startswith("api:") for hit in hits)
    assert all(hit["citation"].startswith(f"fixture@{result.commit_sha}:") for hit in hits)
    assert all(hit["label"] == "extracted" for hit in hits)
    denied = call(
        build_server(cfg, ["nobody"], embedder=QueryVector()), "search_code", {"query": "owner"}
    )
    assert not denied.is_error and denied.structured_content["hits"] == []
    for bad in (
        {"query": "owner", "k": 0},
        {"query": "owner", "source_types": ["secrets"]},
        {"query": " "},
    ):
        assert call(server, "search_code", bad).is_error


def test_get_symbol_returns_parts_parent_and_nothing_when_unauthorized(indexed):
    cfg, result = indexed
    found = call(build_server(cfg, ["team"]), "get_symbol", {"nkey": CONTROLLER})
    symbol = found.structured_content
    assert [part["nkey"] for part in symbol["parts"]] == [CONTROLLER]
    assert symbol["parts"][0]["citation"].startswith(f"fixture@{result.commit_sha}:src/")
    assert "service.findOwner" in symbol["parts"][0]["content"]
    assert symbol["parent"]["nkey"] == "java:demo.OwnerRestController"
    hidden = call(build_server(cfg, ["nobody"]), "get_symbol", {"nkey": CONTROLLER})
    assert hidden.structured_content == {
        "nkey": CONTROLLER,
        "parts": [],
        "parent": None,
        "summary": None,
    }


def test_find_dependents_groups_by_relationship(indexed):
    cfg, _ = indexed
    found = call(
        build_server(cfg, ["team"]), "find_dependents", {"nkey": "table:PUBLIC.OWNERS", "hops": 8}
    )
    groups = found.structured_content["by_relationship"]
    assert "java:demo.Owner" in {hit["nkey"] for hit in groups["reads"]}
    assert SERVICE in {hit["nkey"] for hit in groups["calls_api"]}
    narrowed = call(
        build_server(cfg, ["team"]),
        "find_dependents",
        {"nkey": "table:PUBLIC.OWNERS", "hops": 1, "rels": ["reads"]},
    )
    assert set(narrowed.structured_content["by_relationship"]) == {"reads"}
    assert call(
        build_server(cfg, ["team"]), "find_dependents", {"nkey": "table:PUBLIC.OWNERS", "hops": 99}
    ).is_error


def test_get_api_contract_resolves_alias_parameter_names_and_callers(indexed):
    cfg, _ = indexed
    found = call(
        build_server(cfg, ["team"]),
        "get_api_contract",
        {"method": "get", "path": "/petclinic/api/owners/{id}"},
    )
    contract = found.structured_content
    assert [op["nkey"] for op in contract["operations"]] == ["api:GET /owners/{ownerId}"]
    assert [hit["nkey"] for hit in contract["exposed_by"]] == [CONTROLLER]
    assert SERVICE in {hit["nkey"] for hit in contract["called_by"]}
    missing = call(
        build_server(cfg, ["team"]), "get_api_contract", {"method": "DELETE", "path": "/nothing"}
    )
    assert missing.structured_content["operations"] == []
    assert call(
        build_server(cfg, ["team"]), "get_api_contract", {"method": "FETCH", "path": "/owners"}
    ).is_error


def test_business_context_verified_first_drafts_labelled_with_citations(indexed):
    cfg, result = indexed
    found = call(build_server(cfg, ["team"]), "get_business_context", {"domain": "owners"})
    context = found.structured_content
    assert [item["nkey"] for item in context["verified"]] == ["context:ctx-verified"]
    assert [item["label"] for item in context["drafts"]] == ["draft"]
    assert context["verified"][0]["citations"] == [
        {"nkey": CONTROLLER, "cited_commit": result.commit_sha}
    ]
    filtered = call(
        build_server(cfg, ["team"]), "get_business_context", {"domain": "owners", "query": "cached"}
    )
    assert filtered.structured_content["verified"] == []
    assert len(filtered.structured_content["drafts"]) == 1
    hidden = call(build_server(cfg, ["nobody"]), "get_business_context", {"domain": "owners"})
    assert hidden.structured_content["verified"] == hidden.structured_content["drafts"] == []


def test_citations_are_visible_to_readers_only_with_their_item(indexed):
    cfg, _ = indexed
    with psycopg.connect(cfg.reader_db_url) as conn:
        conn.execute("SELECT set_config('kb.groups','nobody',false)")
        assert conn.execute("SELECT count(*) FROM kb_citation").fetchone()[0] == 0
        conn.execute("SELECT set_config('kb.groups','team',false)")
        assert conn.execute("SELECT count(*) FROM kb_citation").fetchone()[0] == 2


def test_vendor_integration_is_explicitly_empty_until_registry_is_indexed(indexed):
    cfg, _ = indexed
    found = call(build_server(cfg, ["team"]), "get_vendor_integration", {"vendor": "acme-pay"})
    assert not found.is_error
    assert found.structured_content == {
        "vendor": "acme-pay",
        "registry": [],
        "versions": [],
        "docs": [],
        "adapters": [],
        "network_paths": [],
    }


def test_operational_failures_are_sanitized_for_client_and_logs(indexed, caplog):
    cfg, _ = indexed
    cfg.reader_db_url = make_conninfo(cfg.reader_db_url, password="SECRET-x9")
    server = build_server(cfg, ["team"])
    failed = call(server, "get_symbol", {"nkey": CONTROLLER})
    assert failed.is_error
    text = " ".join(item.text for item in failed.content)
    assert "SECRET-x9" not in text and "Knowledge base lookup failed" in text
    assert "SECRET-x9" not in caplog.text


def as_url(conninfo, user=None, password=None):
    """Config accepts URL-form DSNs only; keep the isolated test schema's search_path."""
    info = conninfo_to_dict(conninfo)
    user, password = user or info["user"], password or info["password"]
    query = f"?options={quote(info['options'])}" if info.get("options") else ""
    host = f"{info.get('host', 'localhost')}:{info.get('port', 5432)}"
    return f"postgresql://{user}:{password}@{host}/{info['dbname']}{query}"


def test_real_stdio_server_speaks_only_protocol_on_stdout(indexed, tmp_path):
    cfg, _ = indexed
    executable = Path(sys.executable).with_name("kb")
    errors = tmp_path / "stderr.log"
    parameters = StdioServerParameters(
        command=str(executable),
        args=["serve-mcp", "--config", str(cfg.project_root / "config/kb.yaml")],
        cwd=str(cfg.project_root),
        env={
            "KB_DB_URL": as_url(cfg.db_url),
            "KB_READER_DB_URL": as_url(cfg.db_url, "kb_reader", "kb_reader"),
            "KB_DATA_ROOT": str(cfg.store.root),
            "KB_GROUPS": "team",
            "TIKTOKEN_CACHE_DIR": os.environ["TIKTOKEN_CACHE_DIR"],
        },
    )

    async def run():
        with errors.open("w") as log:
            async with stdio_client(parameters, errlog=log) as (read, write):
                async with ClientSession(read, write, read_timeout_seconds=60) as session:
                    await session.initialize()
                    names = {tool.name for tool in (await session.list_tools()).tools}
                    symbol = await session.call_tool("get_symbol", {"nkey": CONTROLLER})
                    return names, symbol

    try:
        names, symbol = anyio.run(run)
    except Exception:
        pytest.fail("stdio server failed; stderr: " + errors.read_text()[-500:])
    assert names == set(TOOLS)
    assert not symbol.is_error and symbol.structured_content["parts"]
    assert "service.findOwner" not in errors.read_text()  # Source never reaches the logs.

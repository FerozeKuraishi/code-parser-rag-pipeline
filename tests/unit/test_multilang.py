import importlib
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parents[1] / "fixtures"
CASES = [
    (
        "typescript",
        "TypeScriptChunker",
        "typescript/owner.service.ts",
        "src/owner.service.ts",
        {"ts:src/owner.service.ts#OwnerService", "ts:src/owner.service.ts#OwnerService.getOwner"},
    ),
    (
        "openapi",
        "OpenAPIChunker",
        "openapi/api.yaml",
        "api.yaml",
        {"api:GET /api/owners/{ownerId}"},
    ),
    (
        "ddl",
        "DDLChunker",
        "sql/schema.sql",
        "schema.sql",
        {"table:PUBLIC.OWNERS", "table:PUBLIC.PETS"},
    ),
    (
        "plsql",
        "PLSQLChunker",
        "plsql/owners.sql",
        "owners.sql",
        {"plsql:OWNER_API", "plsql:OWNER_API.TOUCH_OWNER", "plsql:OWNER_API.COUNT_OWNERS"},
    ),
    (
        "hcl",
        "TerraformChunker",
        "hcl/main.tf",
        "infra/main.tf",
        {"tf:infra:aws_vpc.main", "tf:infra:aws_security_group.web"},
    ),
    (
        "config",
        "ConfigChunker",
        "config/application.yml",
        "application.yml",
        {"config:demo:default:spring", "config:demo:prod:spring"},
    ),
    (
        "markdown",
        "MarkdownChunker",
        "docs/guide.md",
        "guide.md",
        {"doc:demo:guide.md#Local Guide/Setup", "doc:demo:guide.md#Local Guide/Limits"},
    ),
    ("event", "EventChunker", "event/owner.avsc", "events/owner.avsc", {"event:demo.OwnerChanged"}),
]


@pytest.mark.parametrize("module,class_name,fixture,path,expected", CASES)
def test_structural_units_are_stable_bounded_and_cited(module, class_name, fixture, path, expected):
    cls = getattr(importlib.import_module("kb.parse." + module), class_name)
    chunker = cls()
    text = (FIXTURES / fixture).read_text()
    first, _ = chunker.parse("demo", path, text, "old")
    assert expected <= {chunk.nkey for chunk in first}
    assert all(1 <= chunk.start_line <= chunk.end_line <= len(text.splitlines()) for chunk in first)
    from kb.tokens import token_count

    assert all(token_count(chunk.embed_text) <= 1500 for chunk in first)
    shifted, _ = chunker.parse("demo", path, "\n" + text, "new")
    assert [(c.chunk_id, c.content_hash) for c in first] == [
        (c.chunk_id, c.content_hash) for c in shifted
    ]
    assert not chunker.matches("target/" + path)

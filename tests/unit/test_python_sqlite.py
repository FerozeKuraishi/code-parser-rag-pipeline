from pathlib import Path

import pytest

from kb.parse.python import PythonChunker
from kb.parse.registry import ParserRegistry

FIXTURE = Path(__file__).parents[1] / "fixtures/python/database.py"


def test_static_sqlite_tables_have_literal_source_citations_and_containment():
    text = FIXTURE.read_text()
    registry = ParserRegistry(documents={"database.py": text}, groups=["private"])
    chunks, edges, matched = registry.parse("demo", "database.py", text, "sha")
    tables = [c for c in chunks if c.artifact_kind == "embedded_table"]
    assert matched and len(tables) == 2
    assert {c.nkey for c in tables} == {
        "py-sql:database.initialize#table:PUBLIC.OWNERS",
        "py-sql:database.initialize#table:PUBLIC.PETS",
    }
    owner = next(c for c in tables if c.nkey.endswith("OWNERS"))
    assert "first; last" in owner.content
    assert owner.start_line == 6 and owner.end_line == 9
    assert owner.citation == "demo@sha:database.py#L6-L9"
    assert owner.content == "\n".join(text.splitlines()[5:9])
    parent = next(c for c in chunks if c.nkey == "py:database.initialize")
    assert all(
        c.parent_id == parent.chunk_id and c.acl_groups == ["private"] and c.source_type == "db"
        for c in tables
    )
    edges += registry.graph("demo", {"database.py"}, chunks)
    assert any(
        e.rel == "contains" and e.src_key == parent.nkey and e.dst_key == owner.nkey for e in edges
    )
    assert any(
        e.rel == "references" and e.src_key.endswith("PETS") and e.dst_key == owner.nkey
        for e in edges
    )


@pytest.mark.parametrize(
    "value",
    [
        'f"CREATE TABLE {name}(id INT)"',
        '"CREATE TABLE " + name',
        '"CREATE TABLE x(id INT)".format(name)',
    ],
)
def test_dynamic_sql_is_not_promoted_to_a_table(value):
    text = "import sqlite3\n\ndef initialize(name):\n    connection.execute(" + value + ")\n"
    chunks, _ = PythonChunker().parse("demo", "database.py", text, "sha")
    assert not any(c.artifact_kind == "embedded_table" for c in chunks)


def test_sqlite_extraction_needs_an_explicit_dialect_signal():
    chunks, _ = PythonChunker().parse(
        "demo", "database.py", 'DDL = "CREATE TABLE x(id INT)"\n', "sha"
    )
    assert not any(c.source_type == "db" for c in chunks)


def test_unsupported_virtual_table_is_counted_without_source_logging(caplog):
    parser = PythonChunker()
    text = 'import sqlite3\nDDL = "CREATE VIRTUAL TABLE private_table USING fts5(body)"\n'
    chunks, _ = parser.parse("demo", "database.py", text, "sha")
    assert chunks and not any(c.source_type == "db" for c in chunks)
    assert parser.sql_coverage["unsupported_statements"] == 1
    assert "private_table" not in caplog.text


def test_sql_table_hashes_ignore_layout_and_preserve_literal_values():
    text = FIXTURE.read_text()

    def tables(source):
        return {
            c.nkey: c.content_hash
            for c in PythonChunker().parse("demo", "database.py", source, "sha")[0]
            if c.source_type == "db"
        }

    original = tables(text)
    assert original and tables(text.replace("    id INTEGER", " id   INTEGER")) == original
    assert tables(text.replace("first; last", "first;last")) != original


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE private_probe(id INTEGER) unsupported suffix",
        "CREATE TABLE private_probe (id INTEGER,)",
    ],
)
def test_sql_parser_failure_does_not_echo_literal_source(sql, caplog):
    parser = PythonChunker()
    source = "import sqlite3\nDDL = " + repr(sql) + "\n"
    chunks, _ = parser.parse("demo", "database.py", source, "sha")
    assert chunks
    assert "private_probe" not in caplog.text

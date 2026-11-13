import json
from pathlib import Path
from subprocess import TimeoutExpired

import pytest

from kb.config import Chunking
from kb.parse.java import OversizeUnitError
from kb.parse.plsql import PLSQLChunker

FIXTURES = Path(__file__).parents[1] / "fixtures" / "plsql"


def parse(text, **kwargs):
    return PLSQLChunker(**kwargs).parse("demo", "db/owners.sql", text, "sha")


def test_plsql_golden_chunks_are_deterministic():
    chunks, _ = parse((FIXTURES / "owners.sql").read_text())
    golden = [json.loads(line) for line in (FIXTURES / "chunks.jsonl").read_text().splitlines()]
    assert [chunk.model_dump(mode="json") for chunk in chunks] == golden


def test_real_antlr_units_overloads_unicode_and_static_edges():
    text = (FIXTURES / "behavior.sql").read_text(encoding="utf-8")
    chunks, edges = parse(text, groups=["db"])
    by_key = {c.nkey: c for c in chunks}
    assert set(by_key) == {
        'plsql:"OwnerApi"',
        'plsql:"OwnerApi".TOUCH(NUMBER)',
        'plsql:"OwnerApi".TOUCH(VARCHAR2)',
        'plsql:"OwnerApi".RUN_ALL',
        'plsql:"OwnerApi".HELPER',
        "plsql:STANDALONE",
        "plsql:OWNER_AUDIT",
    }
    assert "café  東京" in by_key['plsql:"OwnerApi".TOUCH(NUMBER)'].content
    for chunk in chunks:
        assert chunk.acl_groups == ["db"]
        assert (
            chunk.content
            == "\n".join(text.splitlines()[chunk.start_line - 1 : chunk.end_line]).strip()
        )
    relationships = {(e.src_key, e.rel, e.dst_key) for e in edges}
    assert ('plsql:"OwnerApi".TOUCH(NUMBER)', "writes", 'table:PUBLIC."Owners"') in relationships
    assert ('plsql:"OwnerApi".RUN_ALL', "reads", "table:PUBLIC.OWNERS") in relationships
    assert ('plsql:"OwnerApi".RUN_ALL', "writes", "table:PUBLIC.OLD_OWNERS") in relationships
    assert ('plsql:"OwnerApi".RUN_ALL', "calls", 'plsql:"OwnerApi".HELPER') in relationships
    assert ("plsql:OWNER_AUDIT", "writes", "table:PUBLIC.AUDIT_LOG") in relationships
    assert not any("INVISIBLE_DYNAMIC" in e.dst_key or e.dst_key.endswith(".TOUCH") for e in edges)


def test_whitespace_only_hash_stability_and_literal_changes():
    text = (
        "CREATE OR REPLACE PROCEDURE demo IS\nBEGIN\n -- keep business comment\n NULL;\nEND;\n/\n"
    )
    before = parse(text)[0][0]
    shifted = parse(
        "\n"
        + text.replace(" NULL;", "    NULL ;").replace("business comment", "business    comment")
    )[0][0]
    assert (before.chunk_id, before.content_hash) == (shifted.chunk_id, shifted.content_hash)
    literal = "CREATE OR REPLACE PROCEDURE demo IS BEGIN dbms_output.put_line('a  b'); END;\n/\n"
    before = parse(literal)[0][0]
    changed = parse(literal.replace("a  b", "a b"))[0][0]
    assert before.content_hash != changed.content_hash


def test_large_body_splits_only_at_complete_statements_and_repeats_exception():
    statements = "\n".join(f" -- statement-comment-{i}\n v := {i};" for i in range(50))
    text = (
        "CREATE OR REPLACE PROCEDURE demo IS v NUMBER;\nBEGIN\n"
        + statements
        + "\nEXCEPTION WHEN OTHERS THEN NULL;\nEND;\n/\n"
    )
    chunks, _ = parse(text, settings=Chunking(target_min=20, target_max=100, hard_max=180))
    assert len(chunks) > 1
    assert [c.part for c in chunks] == list(range(1, len(chunks) + 1))
    assert all(
        "PROCEDURE demo" in c.content and "EXCEPTION WHEN OTHERS THEN NULL;" in c.content
        for c in chunks
    )
    for i in range(50):
        assert sum(f"v := {i};" in c.content for c in chunks) == 1
        assert sum(f"-- statement-comment-{i}\n" in c.content for c in chunks) == 1


def test_indivisible_large_statement_fails():
    text = "CREATE PROCEDURE demo IS BEGIN dbms_output.put_line('" + "item " * 500 + "'); END;\n/\n"
    with pytest.raises(OversizeUnitError):
        parse(text, settings=Chunking(target_min=10, target_max=30, hard_max=100))


def test_invalid_source_diagnostic_is_sanitized(caplog):
    with pytest.raises(ValueError) as error:
        parse("CREATE PROCEDURE SECRET_SOURCE_MARKER IS !!!")
    assert "SECRET_SOURCE_MARKER" not in str(error.value) + caplog.text


def test_input_limit_and_timeout_are_bounded_and_sanitized(monkeypatch):
    calls = []

    def timeout(*args, **kwargs):
        calls.append(kwargs)
        raise TimeoutExpired(args[0], 45, output=b"SOURCE_SECRET")

    monkeypatch.setattr("kb.parse.plsql.subprocess.run", timeout)
    with pytest.raises(ValueError, match="input limit"):
        parse("x" * 1_000_001)
    assert not calls
    with pytest.raises(ValueError) as error:
        parse("CREATE PROCEDURE demo IS BEGIN NULL; END;")
    assert calls[0]["timeout"] == 45
    assert "SOURCE_SECRET" not in str(error.value)


def test_generated_parser_manifest_is_verified_before_import(tmp_path, monkeypatch):
    from kb.parse import plsql_worker

    (tmp_path / "manifest.json").write_text('{"files":{"PlSqlLexer.py":"bad"}}')
    (tmp_path / "PlSqlLexer.py").write_text("untrusted")

    class Directory:
        def with_name(self, name):
            return tmp_path

    monkeypatch.setattr(plsql_worker, "Path", lambda value: Directory())
    with pytest.raises(ValueError, match="integrity"):
        plsql_worker.parse({})


def test_excluded_and_generated_files():
    chunker = PLSQLChunker()
    assert not chunker.matches("target/demo.sql")
    assert chunker.parse(
        "demo", "demo.sql", "-- generated by tool\nCREATE PROCEDURE demo IS BEGIN NULL; END;", "sha"
    ) == ([], [])


def test_cte_merge_quoted_identifiers_and_nested_routine_edge_ownership():
    text = """CREATE PROCEDURE outer_proc IS
  PROCEDURE inner_proc IS
  BEGIN
    UPDATE "Table.With.Dot" SET id = 1;
  END;
  n NUMBER;
BEGIN
  WITH named_rows AS (SELECT id FROM source_rows)
  SELECT COUNT(*) INTO n FROM named_rows;
  MERGE INTO targets t USING sources s ON (t.id = s.id)
  WHEN MATCHED THEN UPDATE SET t.val = s.val;
  inner_proc;
END;
/
"""
    _, edges = parse(text)
    relationships = {(e.src_key, e.rel, e.dst_key) for e in edges}
    assert (
        "plsql:OUTER_PROC.INNER_PROC",
        "writes",
        'table:PUBLIC."Table.With.Dot"',
    ) in relationships
    assert ("plsql:OUTER_PROC", "writes", 'table:PUBLIC."Table.With.Dot"') not in relationships
    assert ("plsql:OUTER_PROC", "calls", "plsql:OUTER_PROC.INNER_PROC") in relationships
    assert ("plsql:OUTER_PROC", "reads", "table:PUBLIC.SOURCE_ROWS") in relationships
    assert ("plsql:OUTER_PROC", "reads", "table:PUBLIC.NAMED_ROWS") not in relationships
    assert ("plsql:OUTER_PROC", "writes", "table:PUBLIC.TARGETS") in relationships
    assert ("plsql:OUTER_PROC", "reads", "table:PUBLIC.SOURCES") in relationships


def test_lexer_token_limit_is_enforced_before_parsing(monkeypatch):
    from kb.parse import plsql_worker

    payload = {"text": "NULL; " * 17000}
    with pytest.raises(ValueError, match="token limit"):
        plsql_worker.parse(payload)


def test_q_quoted_literal_whitespace_is_preserved():
    text = "CREATE PROCEDURE demo IS BEGIN dbms_output.put_line(q'[a  b]'); END;\n/\n"
    before = parse(text)[0][0]
    changed = parse(text.replace("a  b", "a b"))[0][0]
    assert before.content_hash != changed.content_hash


def test_subprocess_entry_installs_cpu_and_memory_limits(monkeypatch):
    import io
    import resource
    from types import SimpleNamespace

    from kb.parse import plsql_worker

    limits = []
    monkeypatch.setattr(resource, "setrlimit", lambda kind, value: limits.append((kind, value)))
    monkeypatch.setattr(plsql_worker.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"{}")))
    monkeypatch.setattr(plsql_worker, "parse", lambda payload: {"chunks": [], "edges": []})
    assert plsql_worker.main() == 0
    assert (resource.RLIMIT_CPU, (30, 30)) in limits
    assert (resource.RLIMIT_AS, (1_500_000_000, 1_500_000_000)) in limits

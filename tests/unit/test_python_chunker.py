from pathlib import Path

import pytest

from kb.config import Chunking
from kb.parse.python import PythonChunker
from kb.parse.registry import ParserRegistry, snapshot_documents
from kb.tokens import token_count

FIXTURES = Path(__file__).parents[1] / "fixtures/python"


def parse(text, **kwargs):
    return PythonChunker(**kwargs).parse("demo", "pkg/catalog.py", text, "sha")


def test_python_units_have_stable_symbols_parents_original_citations_and_acl():
    text = (FIXTURES / "catalog.py").read_text()
    chunks, _ = parse(text, groups=["private"])
    by_key = {c.nkey: c for c in chunks}
    assert "py:pkg.catalog.Catalog.accept" in by_key
    method = by_key["py:pkg.catalog.Catalog.accept"]
    assert method.content.startswith("    def accept") or method.content.startswith("def accept")
    assert "return normalize(name)" in method.content
    assert method.parent_id == by_key["py:pkg.catalog.Catalog"].chunk_id
    assert "py:pkg.catalog.refresh" in by_key
    assert "py:pkg.catalog.outer.inner" in by_key
    assert all(c.acl_groups == ["private"] for c in chunks)
    assert all(
        c.commit_sha == "sha" and c.citation.startswith("demo@sha:pkg/catalog.py#L") for c in chunks
    )
    assert all(1 <= c.start_line <= c.end_line <= len(text.splitlines()) for c in chunks)


def test_python_hashes_ignore_formatting_but_preserve_indentation_semantics_and_literals():
    a = "def value(x):\n    if x:\n        first()\n        second()\n"
    equivalent = a.replace("    ", "  ").replace("value(x)", "value( x )")
    moved = a.replace("        second()", "    second()")
    one = next(c for c in parse(a)[0] if c.nkey.endswith(".value"))
    same = next(c for c in parse(equivalent)[0] if c.nkey == one.nkey)
    different = next(c for c in parse(moved)[0] if c.nkey == one.nkey)
    assert one.content_hash == same.content_hash
    assert one.content_hash != different.content_hash
    x = next(c for c in parse('def f():\n    return "a b"\n')[0] if c.nkey.endswith(".f"))
    y = next(c for c in parse('def f():\n    return "ab"\n')[0] if c.nkey == x.nkey)
    assert x.content_hash != y.content_hash


def test_body_edit_changes_only_the_function_hash():
    text = "LIMIT = 2\n\ndef first():\n    return 1\n\ndef second():\n    return 3\n"
    old = {c.chunk_id: c for c in parse(text)[0]}
    new = parse(text.replace("return 1", "return 2"))[0]
    changed = [
        c for c in new if c.chunk_id not in old or c.content_hash != old[c.chunk_id].content_hash
    ]
    assert [c.nkey for c in changed] == ["py:pkg.catalog.first"]


def test_large_function_is_split_at_structure_with_budget_including_context():
    text = (
        "def large(value):\n"
        + "".join(f"    value += {i}\n" for i in range(250))
        + "    return value\n"
    )
    chunks, _ = parse(text, settings=Chunking(target_min=30, target_max=160, hard_max=250))
    parts = [c for c in chunks if c.nkey == "py:pkg.catalog.large"]
    assert len(parts) > 1
    assert all(token_count(c.embed_text) <= 250 for c in chunks)
    assert all("def large(value):" in c.content for c in parts)
    assert any("value += 249" in c.content for c in parts)
    assert any("return value" in c.content for c in parts)


def test_registry_indexes_python_and_resolves_only_proven_imports_and_calls(tmp_path):
    documents = {f"pkg/{p.name}": p.read_text() for p in FIXTURES.glob("*.py")}
    registry = ParserRegistry(documents=documents)
    chunks, edges = [], []
    for path, text in documents.items():
        found, links, matched = registry.parse("demo", path, text, "sha")
        assert matched
        chunks.extend(found)
        edges.extend(links)
    edges.extend(registry.graph("demo", set(documents), chunks))
    assert any(
        e.src_key == "py:pkg.catalog.Catalog.accept"
        and e.rel == "calls"
        and e.dst_key == "py:pkg.rules.clean"
        for e in edges
    )
    assert not any(e.dst_key.endswith(".fetch") for e in edges)
    assert "pkg/rules.py" in registry.dependencies["pkg/catalog.py"]
    file = tmp_path / "sample.py"
    file.write_text("def f():\n    return 1\n")
    assert "sample.py" in snapshot_documents(tmp_path)


def test_shadowed_import_and_dynamic_receiver_do_not_emit_call_guesses():
    text = "from rules import clean\n\ndef f(clean, client):\n    clean()\n    client.clean()\n"
    chunks, edges = PythonChunker(documents={"rules.py": "def clean():\n    pass\n"}).parse(
        "demo", "main.py", text, "sha"
    )
    assert chunks
    assert not any(e.rel == "calls" for e in edges)


def test_syntax_errors_are_sanitized(caplog):
    with pytest.raises(ValueError) as error:
        parse("def private_source(\n")
    assert "private_source" not in str(error.value) + caplog.text


@pytest.mark.parametrize(
    "body",
    [
        "    from unknown import clean\n    clean()\n",
        "    global clean\n    clean()\n",
        (
            "    def outer():\n        clean = supplied\n        def inner():\n"
            "            clean()\n        return inner\n"
        ),
        "    def clean():\n        pass\n    clean = supplied\n    clean()\n",
    ],
)
def test_local_and_enclosing_rebindings_do_not_guess_import_targets(body):
    text = "from rules import clean\n\ndef f():\n" + body
    _, edges = PythonChunker(documents={"rules.py": "def clean():\n    pass\n"}).parse(
        "demo", "main.py", text, "sha"
    )
    assert not any(e.rel == "calls" and e.dst_key == "py:rules.clean" for e in edges)


def test_literal_flask_routes_are_linked_but_unregistered_blueprints_are_not():
    text = """from flask import Flask, Blueprint
app = Flask(__name__)
bp = Blueprint("unregistered", __name__)
@app.get("/items/<int:item_id>")
def item(item_id):
    return item_id
@bp.get("/hidden")
def hidden():
    pass
"""
    _, edges = parse(text)
    assert {(e.src_key, e.dst_key) for e in edges if e.rel == "exposes"} == {
        ("py:pkg.catalog.item", "api:GET /items/{item_id}")
    }


def test_ambiguous_module_names_do_not_resolve_calls():
    docs = {"rules.py": "def clean():\n    pass\n", "src/rules.py": "def clean():\n    pass\n"}
    _, edges = PythonChunker(documents=docs).parse(
        "demo", "main.py", "from rules import clean\n\ndef f():\n    clean()\n", "sha"
    )
    assert not any(e.rel == "calls" for e in edges)


def test_repeated_module_assignments_have_distinct_identities():
    chunks, _ = parse("LIMIT = 1\nLIMIT = 2\n")
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_unknown_star_import_does_not_prove_a_global_call_target():
    text = "def helper():\n    pass\nfrom unknown import *\ndef caller():\n    helper()\n"
    _, edges = parse(text)
    assert not any(e.rel == "calls" for e in edges)


def test_generated_python_is_not_reparsed_as_a_link_dependency():
    text = "def caller():\n    return 1\n"
    documents = {"main.py": text, "generated.py": "# @generated\ninvalid private_source(\n"}
    chunks, edges, matched = ParserRegistry(documents=documents).parse(
        "demo", "main.py", text, "sha"
    )
    assert matched and chunks and not edges

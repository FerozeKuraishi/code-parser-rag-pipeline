from pathlib import Path

import pytest

from kb.config import Chunking
from kb.parse.registry import ParserRegistry, snapshot_documents
from kb.parse.tree_languages import JavaScriptChunker, KotlinChunker
from kb.tokens import token_count

FIXTURES = Path(__file__).parents[1] / "fixtures/structural"


@pytest.mark.parametrize(
    "cls,filename,prefix",
    [
        (JavaScriptChunker, "catalog.js", "js"),
        (KotlinChunker, "catalog.kt", "kt"),
    ],
)
def test_declarations_budgets_citations_and_body_independent_class_outline(cls, filename, prefix):
    text = (FIXTURES / filename).read_text()
    chunks, edges = cls(groups=["private"]).parse("demo", filename, text, "sha")
    outline = next(c for c in chunks if c.artifact_kind == "class_outline")
    method = next(c for c in chunks if ".refresh" in c.nkey)
    assert method.parent_id == outline.chunk_id
    assert method.nkey.startswith(f"{prefix}:{filename}#Catalog.refresh")
    assert all(c.acl_groups == ["private"] and token_count(c.embed_text) <= 1500 for c in chunks)
    assert all(1 <= c.start_line <= c.end_line <= len(text.splitlines()) for c in chunks)
    assert all(c.citation.startswith(f"demo@sha:{filename}#L") for c in chunks)
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert not edges  # structural adapter does not claim resolved call/API links
    edited, _ = cls().parse("demo", filename, text.replace("value + 1", "value + 2"), "sha")
    old = {c.chunk_id: c for c in chunks}
    assert [c.nkey for c in edited if c.content_hash != old[c.chunk_id].content_hash] == [
        method.nkey
    ]


def test_javascript_ast_hash_preserves_automatic_semicolon_insertion():
    parser = JavaScriptChunker()
    one, _ = parser.parse("demo", "a.js", "function f() { return 1; }", "sha")
    two, _ = parser.parse("demo", "a.js", "function f() { return\n1; }", "sha")
    assert one[0].content_hash != two[0].content_hash


@pytest.mark.parametrize("suffix", [".js", ".jsx", ".mjs", ".cjs", ".kt", ".kts"])
def test_registry_and_snapshot_register_explicit_extensions(tmp_path, suffix):
    text = "fun f() = 1\n" if suffix in {".kt", ".kts"} else "const value = 1;\n"
    (tmp_path / ("example" + suffix)).write_text(text)
    docs = snapshot_documents(tmp_path)
    chunks, _, matched = ParserRegistry(documents=docs).parse(
        "demo", "example" + suffix, text, "sha"
    )
    assert matched and chunks


@pytest.mark.parametrize(
    "cls,text",
    [
        (
            JavaScriptChunker,
            "function large(value) {\n"
            + "".join(f"value += {i};\n" for i in range(250))
            + "return value;\n}",
        ),
        (
            KotlinChunker,
            "fun large(value: Int): Int {\n"
            + "".join(f"println({i})\n" for i in range(250))
            + "return value\n}\n",
        ),
    ],
)
def test_large_units_are_lossless_and_header_bounded(cls, text):
    suffix = ".kt" if cls is KotlinChunker else ".js"
    chunks, _ = cls(settings=Chunking(target_min=30, target_max=160, hard_max=250)).parse(
        "demo", "a" + suffix, text, "sha"
    )
    assert len(chunks) > 1
    assert (
        "".join(c.content for c in chunks) == text.rstrip("\n")
        or "".join(c.content for c in chunks) == text
    )
    assert all(token_count(c.embed_text) <= 250 for c in chunks)


def test_recovered_syntax_is_explicit_and_never_claims_symbols(caplog):
    text = "function private_name( {\n"
    chunks, edges = JavaScriptChunker().parse("demo", "a.js", text, "sha")
    assert chunks and not edges
    assert all(c.artifact_kind == "parse_fallback" for c in chunks)
    assert "private_name" not in caplog.text


def test_kotlin_overloads_have_distinct_stable_type_signatures():
    text = (
        "fun accept(value: String): String { return value }\n"
        "fun accept(value: Int): Int { return value }\n"
    )
    chunks, _ = KotlinChunker().parse("demo", "a.kt", text, "sha")
    assert {c.nkey for c in chunks} == {"kt:a.kt#accept(String)", "kt:a.kt#accept(Int)"}


@pytest.mark.parametrize(
    "cls,filename", [(JavaScriptChunker, "catalog.js"), (KotlinChunker, "catalog.kt")]
)
def test_formatting_reuses_hashes(cls, filename):
    text = (FIXTURES / filename).read_text()
    chunks, _ = cls().parse("demo", filename, text, "sha")
    formatted, _ = cls().parse(
        "demo", filename, text.replace("    ", "  ").replace("value + 1", "value  +  1"), "sha"
    )
    assert {c.chunk_id: c.content_hash for c in chunks} == {
        c.chunk_id: c.content_hash for c in formatted
    }

"""Oversized Java methods with nested blocks split at statement boundaries."""

import re
from pathlib import Path

import pytest
from tree_sitter_language_pack import get_parser

from kb.config import Chunking
from kb.parse.java import JavaChunker, OversizeUnitError
from kb.tokens import token_count

OPEN = "void work(boolean ready) {"
KEY = "java:demo.Sample#work(boolean)"
SMALL = Chunking(target_min=20, target_max=80, hard_max=180)
FIXTURE = Path(__file__).parents[1] / "fixtures/java/Nested.java"
LOG = re.compile(r"log\((-?\d+)\);")


def nested_source(count=80):
    lines = [
        "package demo;",
        "",
        "public class Sample {",
        "    void work(boolean ready) {",
        "        // Préparer les données — 準備",
        "        if (ready) {",
    ]
    for i in range(count):
        if i == 10:
            lines.append("            /* bloc é */")
        if i == 40:
            lines += [
                "            for (int k = 0; k < 2; k++) {",
                "                log(-1); // ünï",
                "            }",
            ]
        if i == 60:
            lines += [
                "            if (!ready) {",
                "                log(-2);",
                "            } else {",
                "                log(-3);",
                "            }",
            ]
        lines.append(f"            log({i}); // 第{i}")
    lines += ["        }", "    }", "}"]
    return "\n".join(lines) + "\n"


def expected_order(count=80):
    result = []
    for i in range(count):
        if i == 40:
            result.append(-1)
        if i == 60:
            result.append(-2)
            result.append(-3)
        result.append(i)
    return result


def parts(text, settings=SMALL):
    chunks, _ = JavaChunker(settings).parse("demo", "src/Sample.java", text, "abc")
    methods = [c for c in chunks if c.artifact_kind == "method"]
    return chunks, methods


def interior(text):
    start = text.index(OPEN) + len(OPEN)
    end = text.rindex("\n    }\n}") + len("\n    ")
    return text[start:end]


def payload(chunk):
    assert chunk.content.startswith(OPEN) and chunk.content.endswith("}")
    return chunk.content[len(OPEN) : -1]


def log_lines(text):
    return {
        int(LOG.search(line).group(1)): lineno
        for lineno, line in enumerate(text.splitlines(), 1)
        if LOG.search(line)
    }


def test_fixture_file_matches_generator():
    assert FIXTURE.read_text(encoding="utf-8") == nested_source()


def test_nested_block_splits_at_statement_boundaries():
    text = nested_source()
    chunks, methods = parts(text)
    assert len(methods) > 1
    for method in methods:
        assert method.nkey == KEY
    assert [c.part for c in methods] == list(range(1, len(methods) + 1))
    outline = next(c for c in chunks if c.nkey == "java:demo.Sample")
    for method in methods:
        assert method.parent_id == outline.chunk_id
    assert len(set(c.chunk_id for c in chunks)) == len(chunks)
    for chunk in chunks:
        assert token_count(chunk.embed_text) <= 180
    assert "".join(payload(c) for c in methods) == interior(text)
    assert [int(n) for c in methods for n in LOG.findall(c.content)] == expected_order()
    assert JavaChunker.version == 2
    for chunk in chunks:
        assert chunk.chunker_version == 2


def test_each_part_cites_its_own_lines():
    text = nested_source()
    offset = text.index(OPEN) + len(OPEN)
    rows = log_lines(text)
    for c in parts(text)[1]:
        p = payload(c)
        lead = len(p) - len(p.lstrip())
        trail = len(p) - len(p.rstrip())
        first = text.count("\n", 0, offset + lead) + 1
        last = text.count("\n", 0, offset + len(p) - trail - 1) + 1
        assert (c.start_line, c.end_line) == (first, last)
        for n in LOG.findall(p):
            assert c.start_line <= rows[int(n)] <= c.end_line
        offset += len(p)


def test_blank_line_above_class_keeps_ids_and_hashes():
    text = nested_source()
    shifted = text.replace("public class", "\npublic class", 1)
    original_chunks, _ = parts(text)
    shifted_chunks, _ = parts(shifted)
    assert len(original_chunks) == len(shifted_chunks)
    for original, shifted in zip(original_chunks, shifted_chunks, strict=True):
        assert (original.chunk_id, original.content_hash, original.content) == (
            shifted.chunk_id,
            shifted.content_hash,
            shifted.content,
        )
        assert (shifted.start_line, shifted.end_line) == (
            original.start_line + 1,
            original.end_line + 1,
        )


def test_configured_default_budget():
    text = nested_source(600)
    chunks, methods = parts(text, Chunking())
    assert len(methods) > 1
    for chunk in chunks:
        assert token_count(chunk.embed_text) <= 1500
    assert "".join(payload(c) for c in methods) == interior(text)
    assert [int(n) for c in methods for n in LOG.findall(c.content)] == expected_order(600)


def test_flat_method_keeps_existing_split():
    body = "\n".join(f"log({i});" for i in range(80))
    text = "class Sample { void work(boolean ready) {\n" + body + "\n} }"
    methods = parts(text)[1]
    assert [(c.start_line, c.end_line) for c in methods] == [
        (2, 12),
        (13, 23),
        (24, 34),
        (35, 45),
        (46, 56),
        (57, 67),
        (68, 78),
        (79, 81),
    ]
    assert methods[0].content.startswith("void work(boolean ready) {\nlog(0);\nlog(1);")


def test_nested_giant_literal_still_raises():
    text = (
        "class Sample {\n    void work(boolean ready) {\n"
        '        if (ready) {\n            String s = "' + "abc " * 2000 + '";\n        }\n    }\n}'
    )
    with pytest.raises(OversizeUnitError) as error:
        parts(text)
    assert "abc abc" not in str(error.value)


def test_split_body_direct_byte_budget():
    from kb.parse.java_spans import split_body

    lines = (
        ["class T {", "    void m(boolean r) {", "        if (r) {"]
        + [f"            a{i}(); // é{i}" for i in range(12)]
        + ["        } else {"]
        + [f"            b{i}();" for i in range(12)]
        + ["        }", "        for (int k = 0; k < 3; k++) {"]
        + [f"            c{i}();" for i in range(12)]
        + ["        }", "    }", "}", ""]
    )
    data = "\n".join(lines).encode()
    root = get_parser("java").parse(data).root_node
    method = root.named_children[0].child_by_field_name("body").named_children[0]
    block = method.child_by_field_name("body")
    inner = (block.start_byte + 1, block.end_byte - 1)
    spans = split_body(block, data, lambda b: len(b) <= 120, lambda b: len(b) <= 120)
    assert len(spans) > 1
    assert b"".join(data[s:e] for s, e in spans) == data[inner[0] : inner[1]]
    for i in range(len(spans) - 1):
        assert spans[i + 1][0] == spans[i][1]
    for s, e in spans:
        assert e - s <= 120
        assert not data[s:e].rstrip().endswith(b"{")
    names = (
        [f"a{i}" for i in range(12)] + [f"b{i}" for i in range(12)] + [f"c{i}" for i in range(12)]
    )
    for name in names:
        assert sum(f"{name}();".encode() in data[s:e] for s, e in spans) == 1
    assert split_body(block, data, lambda b: True, lambda b: True) == [inner]
    with pytest.raises(OversizeUnitError):
        split_body(block, data, lambda b: len(b) <= 10, lambda b: len(b) <= 10)


def test_span_lines():
    from kb.parse.java_spans import span_lines

    assert span_lines(b"{\n  a();\n\n  b(); // c\n}", 1, 22) == (2, 4)

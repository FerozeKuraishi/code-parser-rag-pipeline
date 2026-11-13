import json
from pathlib import Path

from kb.models import Chunk
from kb.parse.java import JavaChunker


def test_initializers_keep_identity_when_lines_move():
    text = 'class A { static { System.out.println("init"); } int f() { return 1; } }'
    first = JavaChunker().parse("demo", "A.java", text, "abc")[0]
    shifted = JavaChunker().parse("demo", "A.java", "\n\n" + text, "new")[0]
    assert [(c.chunk_id, c.content_hash) for c in first] == [
        (c.chunk_id, c.content_hash) for c in shifted
    ]


def test_constructor_array_and_varargs_keys():
    chunks = JavaChunker().parse(
        "demo",
        "A.java",
        "package p; class A { A(String name) {} void f(int x[], String... args) {} }",
        "abc",
    )[0]
    assert {"java:p.A#A(String)", "java:p.A#f(int[],String...)"} <= {c.nkey for c in chunks}


def test_checked_in_golden_output():
    fixture = Path(__file__).parents[1] / "fixtures/java/Example.java"
    chunks = JavaChunker().parse("demo", "src/Example.java", fixture.read_text(), "abc")[0]
    assert chunks == [
        Chunk.model_validate(json.loads(line))
        for line in fixture.with_name("chunks.jsonl").read_text().splitlines()
    ]

"""Golden outputs for chunkers without one: any chunk or link change is a visible diff.

Regenerate deliberately (and bump the chunker `version`) with:
    python tests/unit/test_goldens.py --write
"""

import json
import sys
from pathlib import Path

import pytest

from kb.parse.ddl import DDLChunker
from kb.parse.event import EventChunker
from kb.parse.markdown import MarkdownChunker
from kb.parse.typescript import TypeScriptChunker

FIXTURES = Path(__file__).parents[1] / "fixtures"


def read(relative):
    return (FIXTURES / relative).read_text(encoding="utf-8")


def typescript():
    environment = {
        "src/environments/environment.ts": read("typescript/environments/environment.ts")
    }
    chunker = TypeScriptChunker(related_files=environment)
    path = "src/app/pets/pet.service.ts"
    return chunker.parse("demo", path, read("typescript/pet.service.ts"), "sha")


CASES = {
    "typescript": typescript,
    "sql": lambda: DDLChunker().parse("demo", "db/schema.sql", read("sql/schema.sql"), "sha"),
    "docs": lambda: MarkdownChunker().parse("demo", "docs/guide.md", read("docs/guide.md"), "sha"),
    "event": lambda: EventChunker().parse(
        "demo", "events/owner.avsc", read("event/owner.avsc"), "sha"
    ),
}


def rendered(name):
    chunks, edges = CASES[name]()
    return (
        [chunk.model_dump(mode="json") for chunk in chunks],
        [edge.model_dump(mode="json") for edge in edges],
    )


def golden(name, kind):
    return [json.loads(line) for line in read(f"{name}/{kind}.jsonl").splitlines()]


@pytest.mark.parametrize("name", sorted(CASES))
def test_golden_chunks_and_edges_are_deterministic(name):
    chunks, edges = rendered(name)
    assert chunks == golden(name, "chunks")
    assert edges == golden(name, "edges")


if __name__ == "__main__" and sys.argv[1:] == ["--write"]:
    for name in sorted(CASES):
        for kind, records in zip(("chunks", "edges"), rendered(name), strict=True):
            lines = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
            (FIXTURES / name / f"{kind}.jsonl").write_text(lines, encoding="utf-8")

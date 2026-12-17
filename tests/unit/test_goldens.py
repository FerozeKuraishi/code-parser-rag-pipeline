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
from kb.parse.pdf import pdf_to_markdown
from kb.parse.python import PythonChunker
from kb.parse.tree_languages import JavaScriptChunker, KotlinChunker
from kb.parse.typescript import TypeScriptChunker
from kb.parse.vendor import RegistryChunker, VendorChunker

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


def vendor():
    corpus = FIXTURES.parents[1] / "corpus"
    pdf = pdf_to_markdown((corpus / "vendor/acme-pay/v2/error-codes.pdf").read_bytes())
    parts = [
        VendorChunker().parse("corpus", "corpus/vendor/acme-pay/v2/error-codes.pdf", pdf, "sha"),
        VendorChunker().parse(
            "corpus",
            "corpus/vendor/acme-pay/v2/openapi.yaml",
            (corpus / "vendor/acme-pay/v2/openapi.yaml").read_text(encoding="utf-8"),
            "sha",
        ),
        RegistryChunker().parse(
            "corpus",
            "corpus/registry/acme-pay.yaml",
            (corpus / "registry/acme-pay.yaml").read_text(encoding="utf-8"),
            "sha",
        ),
    ]
    return [c for chunks, _ in parts for c in chunks], [e for _, edges in parts for e in edges]


def python():
    parser = PythonChunker(documents={"pkg/rules.py": read("python/rules.py")})
    parts = [
        parser.parse("demo", "pkg/" + path, read("python/" + path), "sha")
        for path in ("catalog.py", "database.py")
    ]
    return [c for chunks, _ in parts for c in chunks], [e for _, edges in parts for e in edges]


def structural():
    parts = [
        cls().parse("demo", name, read("structural/" + name), "sha")
        for cls, name in ((JavaScriptChunker, "catalog.js"), (KotlinChunker, "catalog.kt"))
    ]
    return [c for chunks, _ in parts for c in chunks], [e for _, edges in parts for e in edges]


CASES = {
    "python": python,
    "structural": structural,
    "typescript": typescript,
    "vendor": vendor,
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

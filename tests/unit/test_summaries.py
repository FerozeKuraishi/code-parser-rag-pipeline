from pathlib import Path

import pytest

from kb.config import load_config
from kb.enrich.summarize import Summary, enrich
from kb.parse.java import JavaChunker
from kb.store.fs import FSObjectStore


class Generator:
    def __init__(self):
        self.calls = 0

    def generate(self, prompt, schema):
        self.calls += 1
        return Summary(summary="Returns the stored account value. The caller supplies no inputs.")


def test_summary_cache_is_source_model_and_prompt_specific_and_updates_citations(tmp_path):
    config = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    config.generate.summaries_enabled = True
    store = FSObjectStore(tmp_path)
    generator = Generator()

    def parse(text, sha):
        return JavaChunker().parse("demo", "A.java", text, sha)[0]

    source = "class A { int f() { return 1; } }"
    first = enrich(config, parse(source, "old"), store, generator=generator)
    assert generator.calls == 1  # Class outline is a boundary; the tiny method is not.
    summary = next(chunk for chunk in first if chunk.layer == 2)
    assert summary.generator_model == config.generate.model
    shifted = enrich(config, parse("\n" + source, "new"), store, generator=generator)
    updated = next(chunk for chunk in shifted if chunk.layer == 2)
    assert generator.calls == 1 and updated.content_hash == summary.content_hash
    assert updated.generated_at == summary.generated_at
    assert updated.commit_sha == "new" and updated.start_line == summary.start_line + 1
    config.generate.prompt_version = "summary-v2"
    enrich(config, shifted, store, generator=generator)
    assert generator.calls == 2
    changed = parse(source.replace("class A", "class B"), "third")
    enrich(config, changed, store, generator=generator)
    assert generator.calls == 3


def test_disabled_summaries_do_not_call_model(tmp_path):
    config = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    generator = Generator()
    chunks = JavaChunker().parse("demo", "A.java", "class A {}", "abc")[0]
    assert enrich(config, chunks, FSObjectStore(tmp_path), generator=generator) == chunks
    assert generator.calls == 0


def test_over_budget_summary_does_not_poison_cache(tmp_path):
    config = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    config.generate.summaries_enabled = True
    config.chunking.hard_max = 20
    store = FSObjectStore(tmp_path)
    chunks = JavaChunker().parse("demo", "A.java", "class A {}", "abc")[0]

    class LongGenerator:
        def generate(self, prompt, schema):
            return Summary(summary="Account value is returned. " * 50)

    with pytest.raises(ValueError, match="Summary exceeds"):
        enrich(config, chunks, store, generator=LongGenerator())
    assert not list(tmp_path.rglob("*.json"))
    result = enrich(config, chunks, store, generator=Generator())
    assert any(chunk.layer == 2 for chunk in result)

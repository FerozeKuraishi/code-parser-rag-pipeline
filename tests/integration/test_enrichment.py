import hashlib

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.enrich.summarize import Summary
from kb.ingest import ingest_repo
from kb.retrieve.hybrid import search_code
from kb.sync import sync_repo

pytestmark = pytest.mark.integration


class Generator:
    def __init__(self):
        self.calls = 0

    def generate(self, prompt, schema):
        self.calls += 1
        return Summary(
            summary="The account value is returned. Evidence "
            + hashlib.sha256(prompt.encode()).hexdigest()[:12]
            + "."
        )


def test_enrichment_reuses_source_and_sync_regenerates_only_changed_summary(
    pipeline,  # noqa: F811 - imported pytest fixture
    monkeypatch,
):
    cfg, source, git, repo = pipeline
    first = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    cfg.generate.summaries_enabled = True
    cfg.chunking.summary_min_tokens = 1
    generator = Generator()

    def no_parse(*args):
        raise AssertionError("Enrichment must not parse")

    with monkeypatch.context() as patch:
        patch.setattr("kb.parse.java.JavaChunker.parse", no_parse)
        enriched = ingest_repo(
            cfg,
            "fixture",
            embedder=CountingEmbedder(),
            source=source,
            stage="enrich",
            generator=generator,
        )
    assert enriched.commit_sha == first.commit_sha and enriched.files == 0
    assert enriched.embedded_source == 0 and enriched.embedded_summary == 2
    assert generator.calls == 2
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_chunk WHERE layer=2 AND generator_model=%s "
                "AND prompt_version='summary-v1' AND generated_at IS NOT NULL AND is_current",
                (cfg.generate.model,),
            ).fetchone()[0]
            == 2
        )
    (repo / "A.java").write_text((repo / "A.java").read_text().replace("return 1", "return 2"))
    git("add", ".")
    git("commit", "-m", "changed method")
    result = sync_repo(
        cfg,
        "fixture",
        embedder=CountingEmbedder(),
        source=source,
        generator=generator,
    )
    assert generator.calls == 3
    assert result.embedded_source == result.embedded_summary == 1
    for mode in ("vector", "keyword", "hybrid"):
        hits = search_code(cfg, "account", groups=["team"], mode=mode, embedder=CountingEmbedder())
        assert all(hit.layer != 2 for hit in hits)
        cfg.search.include_summaries = True
        hits = search_code(cfg, "account", groups=["team"], mode=mode, embedder=CountingEmbedder())
        assert any(hit.summary is not None and hit.summary.layer == 2 for hit in hits)
        assert all(hit.layer == 1 and not hit.nkey.startswith("summary:") for hit in hits)
        assert (
            search_code(cfg, "account", groups=["public"], mode=mode, embedder=CountingEmbedder())
            == []
        )
        cfg.search.include_summaries = False

    # k counts sources even when the closest two vector rows share a parent.
    low = str([0.0, 1.0] + [0.0] * 1022)
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            "UPDATE kb_embedding e SET embedding=%s::halfvec(1024) FROM kb_chunk c "
            "WHERE c.chunk_id=e.chunk_id AND c.symbol='demo.A'",
            (low,),
        )
    cfg.search.include_summaries = True
    for mode in ("vector", "keyword", "hybrid"):
        limited = search_code(
            cfg, "value", groups=["team"], mode=mode, k=2, embedder=CountingEmbedder()
        )
        assert len(limited) == len({hit.chunk_id for hit in limited}) == 2

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.reembed import reembed_repo

pytestmark = pytest.mark.integration


def test_reembed_never_parses_and_keeps_active_model_and_watermark(pipeline, monkeypatch):  # noqa: F811
    cfg, source, _, _ = pipeline
    first = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    cfg.embed.models["alternate"] = cfg.embed.models[cfg.embed.active].model_copy()

    def no_parse(*args):
        raise AssertionError("Re-embedding must not parse")

    monkeypatch.setattr("kb.parse.java.JavaChunker.parse", no_parse)
    embedder = CountingEmbedder()
    result = reembed_repo(cfg, "fixture", "alternate", embedder=embedder)
    assert result.embedded == embedder.count == 2
    assert reembed_repo(cfg, "fixture", "alternate", embedder=embedder).embedded == 0
    assert embedder.count == 2 and cfg.embed.active != "alternate"
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute("SELECT last_indexed_sha FROM kb_repo").fetchone()[0] == first.commit_sha
        )
        assert conn.execute(
            "SELECT embed_model,count(*) FROM kb_embedding "
            "GROUP BY embed_model ORDER BY embed_model"
        ).fetchall() == [("alternate", 2), (cfg.embed.active, 2)]


def test_failed_reembed_publishes_no_target_vectors(pipeline):  # noqa: F811
    cfg, source, _, _ = pipeline
    ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    cfg.embed.models["alternate"] = cfg.embed.models[cfg.embed.active].model_copy()
    with pytest.raises(RuntimeError):
        reembed_repo(cfg, "fixture", "alternate", embedder=CountingEmbedder(fail=True))
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_embedding WHERE embed_model='alternate'"
            ).fetchone()[0]
            == 0
        )

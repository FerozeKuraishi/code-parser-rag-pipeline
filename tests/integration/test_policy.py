import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.reembed import reembed_repo
from kb.store.fs import FSObjectStore
from kb.sync import sync_repo

pytestmark = pytest.mark.integration


def test_policy_upgrade_reparses_before_models(pipeline, tmp_path):  # noqa: F811
    cfg, source, git, repo = pipeline
    file = repo / "A.java"
    file.write_text(
        file.read_text().replace("int value()", 'String extra="SENTINELSECRET_abc"; int value()')
    )
    git("add", ".")
    git("commit", "-m", "new policy fixture")
    config_dir = tmp_path / "policy/config"
    config_dir.mkdir(parents=True)
    scanner_config = config_dir / "gitleaks.toml"
    scanner_config.write_bytes((cfg.project_root / "config/gitleaks.toml").read_bytes())
    cfg.project_root = config_dir.parent
    first = ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    scanner_config.write_text(
        scanner_config.read_text()
        + """
[[rules]]
id = "sentinel-policy"
description = "Fixture policy upgrade"
regex = """
        + "'''SENTINELSECRET_[A-Za-z0-9]+'''"
        + "\n"
    )
    with pytest.raises(ValueError, match="Source policy changed"):
        ingest_repo(cfg, "fixture", stage="enrich", source=source, embedder=CountingEmbedder())
    with pytest.raises(ValueError, match="Source policy changed"):
        reembed_repo(cfg, "fixture", cfg.embed.active, embedder=CountingEmbedder())

    class SafeEmbedder(CountingEmbedder):
        def embed_documents(self, texts):
            assert not any("SENTINELSECRET" in text for text in texts)
            return super().embed_documents(texts)

    result = sync_repo(cfg, "fixture", source=source, embedder=SafeEmbedder())
    assert result.commit_sha == first.commit_sha and result.files == 1
    with psycopg.connect(cfg.db_url) as conn:
        assert not any(
            "SENTINELSECRET" in row[0]
            for row in conn.execute("SELECT content FROM kb_chunk WHERE is_current")
        )
    assert sync_repo(cfg, "fixture", source=source, embedder=SafeEmbedder()).files == 0


def test_acl_revocation_propagates_on_unchanged_commit(pipeline):  # noqa: F811
    cfg, source, _, _ = pipeline
    first = ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute("UPDATE kb_repo SET acl_groups=ARRAY['restricted'] WHERE repo='fixture'")
    result = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert result.commit_sha == first.commit_sha and result.embedded == 0
    with psycopg.connect(cfg.db_url) as conn:
        assert conn.execute(
            "SELECT DISTINCT acl_groups FROM kb_chunk WHERE is_current"
        ).fetchall() == [(["restricted"],)]
        assert conn.execute(
            "SELECT DISTINCT acl_groups FROM kb_embedding WHERE is_current"
        ).fetchall() == [(["restricted"],)]


def test_same_sha_crash_cannot_restore_old_policy(pipeline, monkeypatch):  # noqa: F811
    cfg, source, _, _ = pipeline
    ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    original = FSObjectStore.write_json

    def crash(self, key, value):
        if key.endswith("/publication.json"):
            raise SystemExit("Simulated termination after DB commit")
        return original(self, key, value)

    cfg.chunking.hard_max = 2000
    with monkeypatch.context() as patch:
        patch.setattr(FSObjectStore, "write_json", crash)
        with pytest.raises(SystemExit):
            ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    cfg.chunking.hard_max = 1500
    assert sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder()).files == 1

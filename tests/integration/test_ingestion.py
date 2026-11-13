import shutil
import subprocess
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from kb.config import load_config
from kb.ingest import ingest_repo
from kb.retrieve.vector import search_vector
from kb.source import GitSourceRepo

pytestmark = pytest.mark.integration
ROOT = Path(__file__).parents[2]


class CountingEmbedder:
    def __init__(self, fail=False):
        self.count = 0
        self.fail = fail

    def embed_documents(self, texts):
        self.count += len(texts)
        assert not any("ghp_" in text for text in texts)
        if self.fail:
            raise RuntimeError("Planted embedding failure")
        return [[1.0] + [0.0] * 1023 for _ in texts]

    def embed_query(self, query):
        return [1.0] + [0.0] * 1023


@pytest.fixture
def pipeline(initialized_db, tmp_path):
    url, _ = initialized_db
    cfg = load_config(ROOT / "config/kb.yaml")
    cfg.db_url = url
    cfg.reader_db_url = make_conninfo(url, user="kb_reader", password="kb_reader")
    cfg.store.root = tmp_path / "data"
    if not Path(cfg.gitleaks_path).is_file():
        cfg.gitleaks_path = shutil.which("gitleaks") or str(ROOT / ".build/tools/gitleaks")
    repo = tmp_path / "git"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    git("init", "-b", "main")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "user.name", "Fixture")
    import random
    import string

    token = "ghp_" + "".join(random.Random(17).choices(string.ascii_letters + string.digits, k=36))
    (repo / "A.java").write_text(
        f'package demo; class A {{ String token = "{token}"; int value() {{ return 1; }} }}'
    )
    git("add", ".")
    git("commit", "-m", "first")
    git("remote", "add", "origin", str(repo))
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,branch,acl_groups) "
            "VALUES ('fixture','public-fixture','main',ARRAY['team'])"
        )
    return cfg, GitSourceRepo(repo), git, repo


def test_full_ingestion_is_idempotent_searchable_and_group_filtered(pipeline):
    cfg, source, _, _ = pipeline
    embedder = CountingEmbedder()
    first = ingest_repo(cfg, "fixture", embedder=embedder, source=source)
    assert first.chunks == first.embedded == 2
    second = ingest_repo(cfg, "fixture", embedder=embedder, source=source)
    assert second.embedded == 0
    assert second.reused == 2
    assert embedder.count == 2
    hits = search_vector(cfg, "value", groups=["team"], repo="fixture", embedder=embedder)
    assert len(hits) == 2
    assert all(f"fixture@{first.commit_sha}:A.java#L" in hit.citation for hit in hits)
    assert any("[REDACTED]" in hit.content for hit in hits)
    assert search_vector(cfg, "value", groups=["public"], embedder=embedder) == []


def test_embedding_failure_preserves_published_generation_and_retry_converges(pipeline):
    cfg, source, git, repo = pipeline
    first = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    (repo / "A.java").write_text((repo / "A.java").read_text().replace("return 1", "return 2"))
    git("add", ".")
    git("commit", "-m", "change one method")
    with pytest.raises(RuntimeError, match="Planted"):
        ingest_repo(cfg, "fixture", embedder=CountingEmbedder(fail=True), source=source)
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute("SELECT last_indexed_sha FROM kb_repo WHERE repo='fixture'").fetchone()[0]
            == first.commit_sha
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_chunk WHERE is_current AND commit_sha=%s",
                (first.commit_sha,),
            ).fetchone()[0]
            == 2
        )
    retry = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    assert retry.embedded == 1
    assert retry.reused == 1

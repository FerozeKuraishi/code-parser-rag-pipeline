import subprocess
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from kb.config import load_config
from kb.ingest import ingest_repo, pin_repo, register_repo
from kb.jobs import PostgresJobQueue, run_one
from kb.source import GitSourceRepo
from kb.sync import reconcile_repo, sync_repo
from kb.watch import handlers, poll_once

pytestmark = pytest.mark.integration


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


class _UnitEmbedder:
    def embed_documents(self, texts):
        return [[1.0] + [0.0] * 1023 for _ in texts]

    def embed_query(self, query):
        return [1.0] + [0.0] * 1023

    def close(self):
        pass


def test_pinned_repository_resists_sync_watch_and_rolls_back_to_locked_sha(
    initialized_db, tmp_path, monkeypatch
):
    url, _ = initialized_db
    cfg = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    cfg.db_url = url
    cfg.reader_db_url = make_conninfo(url, user="kb_reader", password="kb_reader")
    cfg.store.root = tmp_path / "data"

    upstream = tmp_path / "upstream"
    upstream.mkdir()
    _git(upstream, "init", "-b", "main")
    _git(upstream, "config", "user.email", "test@example.invalid")
    _git(upstream, "config", "user.name", "Test")
    (upstream / "Owner.java").write_text(
        'package demo;\npublic class Owner {\n  public String name() { return "v1"; }\n}\n'
    )
    _git(upstream, "add", ".")
    _git(upstream, "commit", "-m", "v1")
    sha1 = _git(upstream, "rev-parse", "HEAD")

    (upstream / "Owner.java").write_text(
        'package demo;\npublic class Owner {\n  public String name() { return "v2"; }\n}\n'
    )
    _git(upstream, "add", ".")
    _git(upstream, "commit", "-m", "v2")
    sha2 = _git(upstream, "rev-parse", "HEAD")

    register_repo(cfg, str(upstream), "demo", "main", ["public"], local=True)
    embedder = _UnitEmbedder()
    monkeypatch.setattr("kb.embed.cache.OllamaEmbedder", lambda _c: embedder)

    # Unpinned initial ingest indexes sha2 (branch tip).
    first = ingest_repo(cfg, "demo", embedder=embedder)
    assert first.commit_sha == sha2

    # Pinning to sha1 and running poll_once + worker rolls the index back to sha1!
    pin_repo(cfg, "demo", sha1)
    queue = PostgresJobQueue(url)
    scheduled = poll_once(cfg, queue)
    assert len(scheduled) == 1
    outcome = run_one(queue, handlers(cfg))
    assert outcome["status"] == "succeeded"
    assert outcome["result"]["commit_sha"] == sha1

    # Advance upstream to sha3; neither poll_once, sync_repo, nor reconcile_repo advances past sha1!
    (upstream / "Owner.java").write_text(
        'package demo;\npublic class Owner {\n  public String name() { return "v3"; }\n}\n'
    )
    _git(upstream, "add", ".")
    _git(upstream, "commit", "-m", "v3")
    sha3 = _git(upstream, "rev-parse", "HEAD")
    assert GitSourceRepo(cfg.store.root / "repos/demo").head("main") == sha3

    assert poll_once(cfg, queue) == []
    assert sync_repo(cfg, "demo", embedder=embedder).commit_sha == sha1
    assert reconcile_repo(cfg, "demo", embedder=embedder).commit_sha == sha1

    with psycopg.connect(cfg.reader_db_url) as conn:
        conn.execute("SELECT set_config('kb.groups','public',true)")
        commits = {
            row[0]
            for row in conn.execute(
                "SELECT commit_sha FROM kb_chunk WHERE repo='demo' AND is_current"
            )
        }
        content = conn.execute(
            "SELECT content FROM kb_chunk "
            "WHERE repo='demo' AND is_current AND artifact_kind='method'"
        ).fetchone()[0]
    assert commits == {sha1}
    assert '"v1"' in content

    # Clearing the pin restores ordinary branch-following behavior to sha3!
    pin_repo(cfg, "demo", None)
    synced = sync_repo(cfg, "demo", embedder=embedder)
    assert synced.commit_sha == sha3

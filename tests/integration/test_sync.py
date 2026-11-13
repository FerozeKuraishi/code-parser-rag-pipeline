import hashlib

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.citations import current_hashes
from kb.ingest import ingest_repo
from kb.parse.registry import registry_version
from kb.store.fs import FSObjectStore
from kb.sync import reconcile_repo, sync_repo

pytestmark = pytest.mark.integration


@pytest.fixture
def indexed(pipeline):  # noqa: F811 - imported pytest fixture
    cfg, source, git, repo = pipeline
    (repo / "B.java").write_text("package demo; class B { int other() { return 3; } }")
    git("add", ".")
    git("commit", "-m", "second file")
    first = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    return cfg, source, git, repo, first


def commit(git, message="edit"):
    git("add", ".")
    git("commit", "-m", message)


def edit_value(repo, replacement="return 2"):
    file = repo / "A.java"
    file.write_text(file.read_text().replace("return 1", replacement))


def spy_parse(monkeypatch):
    from kb.parse.java import JavaChunker

    original = JavaChunker.parse
    paths = []

    def traced(self, repo, path, text, sha):
        paths.append(path)
        return original(self, repo, path, text, sha)

    monkeypatch.setattr(JavaChunker, "parse", traced)
    return paths


def test_one_method_sync_parses_one_file_and_embeds_one_chunk(indexed, monkeypatch):
    cfg, source, git, repo, _ = indexed
    paths = spy_parse(monkeypatch)
    edit_value(repo)
    commit(git)
    embedder = CountingEmbedder()
    result = sync_repo(cfg, "fixture", source=source, embedder=embedder)
    assert paths == ["A.java"]
    assert result.files == result.embedded == embedder.count == 1
    assert result.reused == 3 and result.mode == "sync"
    paths.clear()
    assert sync_repo(cfg, "fixture", source=source, embedder=embedder).files == 0
    assert paths == [] and embedder.count == 1


def test_reformat_changes_lines_without_embeddings(indexed):
    cfg, source, git, repo, _ = indexed
    edit_value(repo, "return\n    1")
    commit(git)
    result = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert result.files == 1 and result.embedded == 0
    with psycopg.connect(cfg.db_url) as conn:
        start, end = conn.execute(
            "SELECT start_line,end_line FROM kb_chunk "
            "WHERE nkey='java:demo.A#value()' AND is_current"
        ).fetchone()
        assert end > start


def test_insert_method_preserves_old_method_hash(indexed):
    cfg, source, git, repo, _ = indexed
    with psycopg.connect(cfg.db_url) as conn:
        before = conn.execute(
            "SELECT content_hash FROM kb_chunk WHERE nkey='java:demo.A#value()'"
        ).fetchone()[0]
    file = repo / "A.java"
    file.write_text(
        file.read_text().replace("int value()", "int extra() { return 4; }\nint value()")
    )
    commit(git)
    result = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert result.embedded == 2  # New method plus the changed class outline.
    with psycopg.connect(cfg.db_url) as conn:
        after, sha = conn.execute(
            "SELECT content_hash,commit_sha FROM kb_chunk WHERE nkey='java:demo.A#value()'"
        ).fetchone()
        assert after == before and sha == result.commit_sha


def test_delete_retires_method_summary_vectors_and_only_changed_file_edges(indexed):
    cfg, source, git, repo, _ = indexed
    with psycopg.connect(cfg.db_url) as conn:
        parent = conn.execute(
            "SELECT chunk_id FROM kb_chunk WHERE nkey='java:demo.A#value()'"
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO kb_chunk
            (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,parent_id,
             start_line,end_line,acl_groups,content,embed_text,lexical_text,
             content_hash,chunker_version)
            SELECT 'summary','summary:value','code','summary',2,repo,path,commit_sha,
                   symbol,chunk_id,
                   start_line,end_line,acl_groups,'summary','summary','summary',content_hash,1
            FROM kb_chunk WHERE chunk_id=%s""",
            (parent,),
        )
        conn.execute(
            """INSERT INTO kb_embedding
            SELECT 'summary',embed_model,content_hash,acl_groups,true,embedding
            FROM kb_embedding WHERE chunk_id=%s""",
            (parent,),
        )
        conn.execute(
            "INSERT INTO kb_edge VALUES "
            "('a','calls','x','fixture','A.java'),('b','calls','y','fixture','B.java')"
        )
    file = repo / "A.java"
    file.write_text(file.read_text().replace("int value() { return 1; }", ""))
    commit(git)
    result = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert result.retired == 2
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_chunk WHERE chunk_id=ANY(%s) AND is_current",
                ([parent, "summary"],),
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_embedding WHERE chunk_id=ANY(%s) AND is_current",
                ([parent, "summary"],),
            ).fetchone()[0]
            == 0
        )
        assert conn.execute(
            "SELECT DISTINCT path FROM kb_edge WHERE repo='fixture'"
        ).fetchall() == [("B.java",)]


def test_rename_retires_old_path_and_indexes_new_path(indexed):
    cfg, source, git, repo, _ = indexed
    git("mv", "A.java", "Renamed.java")
    commit(git)
    result = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert result.files == 1 and result.retired == 2 and result.embedded == 2
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_chunk WHERE path='A.java' AND is_current"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_chunk WHERE path='Renamed.java' AND is_current"
            ).fetchone()[0]
            == 2
        )


def test_force_push_falls_back_to_blob_reconciliation(indexed, monkeypatch):
    cfg, source, git, repo, _ = indexed
    paths = spy_parse(monkeypatch)
    edit_value(repo)
    git("add", ".")
    tree = git("write-tree")
    root = git("commit-tree", tree, "-m", "rewritten root")
    git("update-ref", "refs/heads/main", root)
    result = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert result.mode == "reconcile" and result.embedded == 1
    assert paths == ["A.java"]


def test_reconcile_repairs_only_blob_mismatches(indexed, monkeypatch):
    cfg, source, _, _, _ = indexed
    paths = spy_parse(monkeypatch)
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute("UPDATE kb_file SET blob_sha='incorrect' WHERE path='A.java'")
    result = reconcile_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert paths == ["A.java"] and result.embedded == 0


def test_interruption_after_caching_leaves_watermark_and_retry_reuses_vector(indexed, monkeypatch):
    cfg, source, git, repo, first = indexed
    edit_value(repo)
    commit(git)
    original = FSObjectStore.write_json

    def crash(self, key, value):
        original(self, key, value)
        if key.startswith("cache/embeddings/"):
            raise SystemExit("Simulated worker termination")

    with monkeypatch.context() as patch:
        patch.setattr(FSObjectStore, "write_json", crash)
        with pytest.raises(SystemExit):
            sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute("SELECT last_indexed_sha FROM kb_repo WHERE repo='fixture'").fetchone()[0]
            == first.commit_sha
        )
    result = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert result.embedded == 0 and result.commit_sha != first.commit_sha


def test_changed_citation_marks_verified_context_stale(indexed):
    cfg, source, git, repo, first = indexed
    with psycopg.connect(cfg.db_url) as conn:
        cited = current_hashes(conn, "fixture")["java:demo.A#value()"]
        conn.execute(
            "INSERT INTO kb_repo(repo,url,acl_groups) VALUES ('context','fixture',ARRAY['team'])"
        )
        conn.execute(
            """INSERT INTO kb_chunk
            (chunk_id,nkey,source_type,artifact_kind,layer,status,repo,path,commit_sha,
             acl_groups,content,embed_text,lexical_text,content_hash,chunker_version)
            VALUES ('rule','rule:value','context','rule',4,'verified','context','rule.md','abc',
                    ARRAY['team'],'rule','rule','rule',%s,1)""",
            (hashlib.sha256(b"rule").digest(),),
        )
        conn.execute(
            "INSERT INTO kb_citation VALUES ('rule','java:demo.A#value()',%s,%s)",
            (first.commit_sha, cited),
        )
    edit_value(repo)
    commit(git)
    sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute("SELECT status FROM kb_chunk WHERE chunk_id='rule'").fetchone()[0]
            == "stale"
        )


def test_chunker_version_bump_reparses_but_does_not_reembed_identical_text(indexed, monkeypatch):
    cfg, source, _, _, _ = indexed
    from kb.parse.java import JavaChunker

    paths = spy_parse(monkeypatch)
    monkeypatch.setattr(JavaChunker, "version", JavaChunker.version + 1)
    result = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert sorted(paths) == ["A.java", "B.java"] and result.embedded == 0
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute("SELECT chunker_version FROM kb_repo WHERE repo='fixture'").fetchone()[0]
            == registry_version()
        )

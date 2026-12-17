"""An unchanged source can gain or lose links when a different file changes."""

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.sync import sync_repo

pytestmark = pytest.mark.integration


def edges(cfg):
    with psycopg.connect(cfg.db_url) as conn:
        return set(
            conn.execute(
                "SELECT path,src_key,rel,dst_key FROM kb_edge WHERE repo='fixture'"
            ).fetchall()
        )


def commit(git, message):
    git("add", ".")
    git("commit", "-m", message)


@pytest.mark.parametrize("adding", [True, False])
def test_target_change(pipeline, adding):  # noqa: F811
    cfg, source, git, repo = pipeline
    cfg.generate.summaries_enabled = False
    args = dict(source=source, embedder=CountingEmbedder())
    target = repo / "B.java"
    body = "package demo; class B { void save() {} }"
    (repo / "Caller.java").write_text(
        "package demo; class Caller { B b; void run() { b.save(); } }"
    )
    (repo / "guide.md").write_text("# Guide\njava:demo.B#save()\n")
    (repo / "other.md").write_text("# Unrelated\njava:demo.A#value()\n")
    if not adding:
        target.write_text(body)
    commit(git, "initial")
    ingest_repo(cfg, "fixture", **args)

    if adding:
        target.write_text(body)
    else:
        target.unlink()
    commit(git, "change only B")
    result = sync_repo(cfg, "fixture", **args)
    assert result.files == int(adding)
    assert result.embedded == (2 if adding else 0)
    incremental = edges(cfg)
    result = sync_repo(cfg, "fixture", **args)
    assert result.files == result.embedded == 0

    ingest_repo(cfg, "fixture", **args)
    assert incremental == edges(cfg)
    expected = {
        ("Caller.java", "java:demo.Caller#run()", "calls", "java:demo.B#save()"),
        ("guide.md", "doc:fixture:guide.md#Guide", "mentions", "java:demo.B#save()"),
    }
    if adding:
        assert expected <= incremental
    else:
        assert expected.isdisjoint(incremental)


def test_overload_ambiguity_and_failed_publication(pipeline, monkeypatch):  # noqa: F811
    cfg, source, git, repo = pipeline
    args = dict(source=source, embedder=CountingEmbedder())
    (repo / "Caller.java").write_text(
        "package demo; class Caller { B b; void run() { b.save(1); } }"
    )
    target = repo / "B.java"
    initial = "package demo; class B { void save(int id) {} }"
    target.write_text(initial)
    commit(git, "one overload")
    first = ingest_repo(cfg, "fixture", **args)
    original = edges(cfg)
    call = ("Caller.java", "java:demo.Caller#run()", "calls", "java:demo.B#save(int)")
    assert call in original
    target.write_text(initial[:-1] + " void save(String id) {} }")
    commit(git, "ambiguous overload")

    def interrupt(*args):
        raise RuntimeError("interrupt after edge replacement")

    with monkeypatch.context() as patch:
        patch.setattr("kb.load.mark_stale", interrupt)
        with pytest.raises(RuntimeError, match="interrupt"):
            sync_repo(cfg, "fixture", **args)
    assert edges(cfg) == original
    with psycopg.connect(cfg.db_url) as conn:
        assert conn.execute(
            "SELECT last_indexed_sha FROM kb_repo WHERE repo='fixture'"
        ).fetchone() == (first.commit_sha,)

    sync_repo(cfg, "fixture", **args)
    assert not any(path == "Caller.java" and rel == "calls" for path, _, rel, _ in edges(cfg))
    target.write_text(initial)
    commit(git, "resolve ambiguity")
    assert sync_repo(cfg, "fixture", **args).embedded == 0
    assert edges(cfg) == original

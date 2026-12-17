from pathlib import Path

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.retrieve.vector import search_vector
from kb.sync import sync_repo

pytestmark = pytest.mark.integration


def test_python_scan_embed_sync_citations_acl_and_atomic_failure(pipeline):  # noqa: F811
    cfg, source, git, repo = pipeline
    text = "def first():\n    return 1\n\ndef second():\n    return 3\n"
    (repo / "sample.py").write_text(text)
    git("add", ".")
    git("commit", "-m", "add Python fixture")
    initial = ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    again = ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert initial.embedded == initial.chunks == 5  # two Java, three Python
    assert again.embedded == 0 and again.reused == 5
    hits = search_vector(cfg, "first", repo="fixture", groups=["team"], embedder=CountingEmbedder())
    python_hits = [h for h in hits if h.nkey.startswith("py:sample")]
    assert len(python_hits) == 3
    assert all(
        h.citation.startswith(f"fixture@{initial.commit_sha}:sample.py#L") for h in python_hits
    )
    assert not search_vector(cfg, "first", groups=["public"], embedder=CountingEmbedder())

    (repo / "sample.py").write_text(text.replace("return 1", "return 2"))
    git("add", ".")
    git("commit", "-m", "change one Python body")
    with pytest.raises(RuntimeError, match="Planted"):
        sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder(fail=True))
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute("SELECT last_indexed_sha FROM kb_repo WHERE repo='fixture'").fetchone()[0]
            == initial.commit_sha
        )
        assert conn.execute("SELECT count(*) FROM kb_chunk WHERE is_current").fetchone()[0] == 5
    changed = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert changed.embedded == 1 and changed.reused == 4

    (repo / "sample.py").write_text(text.replace("return 1", "return 2").replace("    ", "  "))
    git("add", ".")
    git("commit", "-m", "format Python without changing its AST")
    formatted = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert formatted.embedded == 0 and formatted.reused == 5


@pytest.mark.parametrize("filename", ["catalog.js", "catalog.kt"])
def test_tree_language_body_edit_reembeds_one_method_and_preserves_citations(pipeline, filename):  # noqa: F811
    cfg, source, git, repo = pipeline
    text = (Path(__file__).parents[1] / "fixtures/structural" / filename).read_text()
    (repo / filename).write_text(text)
    git("add", ".")
    git("commit", "-m", "add structural language fixture")
    first = ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert first.chunks > 4
    (repo / filename).write_text(text.replace("value + 1", "value + 2"))
    git("add", ".")
    git("commit", "-m", "change one structural method")
    changed = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert changed.embedded == 1 and changed.reused == first.chunks - 1
    hits = search_vector(cfg, "refresh", groups=["team"], embedder=CountingEmbedder())
    assert any(f":{filename}#L" in h.citation for h in hits)
    assert all(h.citation.startswith(f"fixture@{changed.commit_sha}:") for h in hits)

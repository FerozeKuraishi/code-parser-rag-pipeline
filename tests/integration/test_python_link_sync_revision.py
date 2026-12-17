"""Real database sync: refresh unchanged callers when Python import candidates change."""

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.parse.registry import ParserRegistry
from kb.sync import sync_repo

pytestmark = pytest.mark.integration


def calls(config):
    with psycopg.connect(config.db_url) as conn:
        return set(conn.execute("SELECT src_key,dst_key FROM kb_edge WHERE rel='calls'").fetchall())


def commit(git, message):
    git("add", ".")
    git("commit", "-m", message)


def trace(monkeypatch):
    original, paths = ParserRegistry.parse, []

    def traced(self, repo, path, text, sha):
        paths.append(path)
        return original(self, repo, path, text, sha)

    monkeypatch.setattr(ParserRegistry, "parse", traced)
    return paths


@pytest.mark.parametrize("module_path", ["src/pkg/helpers.py", "src/pkg/helpers/__init__.py"])
def test_missing_submodule_addition_and_deletion_refresh_unchanged_caller(
    pipeline,  # noqa: F811
    monkeypatch,
    module_path,
):
    cfg, source, git, repo = pipeline
    (repo / "src/pkg").mkdir(parents=True)
    (repo / "src/pkg/__init__.py").write_text("")
    (repo / "src/main.py").write_text(
        "from pkg.helpers import clean\ndef caller():\n    return clean()\n"
    )
    commit(git, "caller before imported module exists")
    initial = ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    target = ("py:main.caller", "py:pkg.helpers.clean")
    assert target not in calls(cfg)
    paths = trace(monkeypatch)

    module = repo / module_path
    module.parent.mkdir(parents=True, exist_ok=True)
    module.write_text("def clean():\n    return 1\n")
    commit(git, "add previously missing import")
    added = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert "src/main.py" in paths
    assert target in calls(cfg)
    assert added.embedded == 2 and added.reused == initial.chunks

    paths.clear()
    module.unlink()
    commit(git, "remove imported module")
    removed = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert "src/main.py" in paths
    assert target not in calls(cfg)
    assert removed.embedded == 0 and removed.retired == 2
    paths.clear()
    repeated = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert repeated.embedded == 0 and not paths


def test_new_ambiguous_module_removes_old_call_and_removal_restores_it(pipeline, monkeypatch):  # noqa: F811
    cfg, source, git, repo = pipeline
    (repo / "rules.py").write_text("def clean():\n    return 1\n")
    (repo / "main.py").write_text("from rules import clean\ndef caller():\n    return clean()\n")
    commit(git, "unambiguous import")
    initial = ingest_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    target = ("py:main.caller", "py:rules.clean")
    assert target in calls(cfg)
    paths = trace(monkeypatch)

    (repo / "src").mkdir()
    alternative = repo / "src/rules.py"
    alternative.write_text("def clean():\n    return 2\n")
    commit(git, "introduce ambiguous import root")
    ambiguous = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert "main.py" in paths
    assert target not in calls(cfg)
    assert ambiguous.embedded == 2 and ambiguous.reused == initial.chunks

    paths.clear()
    alternative.unlink()
    commit(git, "restore unique import root")
    restored = sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert "main.py" in paths
    assert target in calls(cfg)
    assert restored.embedded == 0 and restored.retired == 2

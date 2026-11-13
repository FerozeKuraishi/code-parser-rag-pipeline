"""Mixed-corpus publication and incremental dependencies, with real scan/RLS gates."""

import json
import re
import shutil
from pathlib import Path

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.parse.registry import ParserRegistry, registry_version
from kb.parse.typescript import TypeScriptChunker
from kb.policy import publication_key
from kb.retrieve.hybrid import search_code
from kb.scan import ScanError, verify_scanned
from kb.store.fs import FSObjectStore
from kb.sync import sync_repo

pytestmark = pytest.mark.integration
FIXTURES = Path(__file__).parents[1] / "fixtures/multilang_sync"
COMPONENT = "frontend/owners.component.ts"
TEMPLATE = "frontend/owners.component.html"
API = "api/openapi.yaml"
SCHEMA = "api/schemas/fields.json"


class ScannedEmbedder(CountingEmbedder):
    def __init__(self, config, sha):
        super().__init__()
        self.config, self.sha, self.texts = config, sha, []

    def embed_documents(self, texts):
        snapshot = self.config.store.root / "raw/fixture" / self.sha
        verify_scanned(snapshot, self.config.project_root / "config/gitleaks.toml")
        assert not (snapshot / "secrets/private.pem").exists()
        self.texts.extend(texts)
        return super().embed_documents(texts)


@pytest.fixture
def mixed(pipeline):  # noqa: F811 - imported reusable disposable repository fixture
    cfg, source, git, repo = pipeline
    shutil.copytree(FIXTURES, repo, dirs_exist_ok=True)
    cfg.generate.summaries_enabled = False
    # Reuse the planted synthetic token, including through both cross-file enrichers.
    token = re.search(r"ghp_[A-Za-z0-9]+", (repo / "A.java").read_text()).group()
    template = repo / TEMPLATE
    template.write_text(template.read_text() + f"\n<!-- {token} -->\n")
    schema = repo / SCHEMA
    document = json.loads(schema.read_text())
    document["description"] += " " + token
    schema.write_text(json.dumps(document, indent=2) + "\n")
    git("add", ".")
    git("commit", "-m", "mixed language fixture")
    return cfg, source, git, repo


@pytest.fixture
def indexed(mixed):
    cfg, source, git, _ = mixed
    embedder = ScannedEmbedder(cfg, git("rev-parse", "HEAD"))
    first = ingest_repo(cfg, "fixture", source=source, embedder=embedder)
    return (*mixed, first)


def commit(git, message):
    git("add", ".")
    git("commit", "-m", message)
    return git("rev-parse", "HEAD")


def spy_registry(monkeypatch):
    original = ParserRegistry.parse
    paths = []

    def traced(self, repo, path, text, sha):
        paths.append(path)
        return original(self, repo, path, text, sha)

    monkeypatch.setattr(ParserRegistry, "parse", traced)
    return paths


def java_hashes(config):
    with psycopg.connect(config.db_url) as conn:
        return conn.execute(
            "SELECT chunk_id,content_hash FROM kb_chunk "
            "WHERE path='A.java' AND is_current ORDER BY chunk_id"
        ).fetchall()


def test_mixed_publication_is_scanned_and_acl_filtered(mixed):
    cfg, source, git, _ = mixed
    embedder = ScannedEmbedder(cfg, git("rev-parse", "HEAD"))
    result = ingest_repo(cfg, "fixture", source=source, embedder=embedder)
    assert result.embedded == embedder.count == result.chunks
    with psycopg.connect(cfg.db_url) as conn:
        rows = conn.execute(
            "SELECT nkey,source_type,acl_groups,content,embed_text FROM kb_chunk WHERE is_current"
        ).fetchall()
        keys = {row[0] for row in rows}
        assert {
            "java:demo.A#value()",
            "ts:frontend/owners.component.ts#OwnersComponent.loadOwners",
            "api:GET /api/owners",
            "table:PUBLIC.OWNERS",
            "table:PUBLIC.VISITS",
            "config:fixture:team:owners",
        } <= keys
        assert {"code", "api", "db", "config", "doc"} <= {row[1] for row in rows}
        assert all(row[2] == ["team"] for row in rows)
        assert not any("ghp_" in row[3] or "ghp_" in row[4] for row in rows)
        assert any("[REDACTED]" in row[4] for row in rows if row[0].startswith("api:"))
        assert any("[REDACTED]" in row[4] for row in rows if row[0].startswith("ts:"))
        assert conn.execute(
            "SELECT 1 FROM kb_edge WHERE rel='calls_api' AND dst_key='api:GET /api/owners'"
        ).fetchone()
        assert conn.execute(
            "SELECT 1 FROM kb_edge WHERE rel='references' AND dst_key='table:PUBLIC.OWNERS'"
        ).fetchone()
        assert conn.execute(
            "SELECT 1 FROM kb_edge WHERE path='docs/owners.md' AND rel='mentions'"
        ).fetchone()
    marker = FSObjectStore(cfg.store.root).read_json(publication_key("fixture", result.commit_sha))
    assert marker["dependencies"][COMPONENT] == [TEMPLATE]
    assert set(marker["dependencies"][API]) == {"api/schemas/owner.json", SCHEMA}
    for mode in ("vector", "keyword", "hybrid"):
        assert search_code(cfg, "owners", groups=["public"], mode=mode, embedder=embedder) == []
        assert search_code(cfg, "owners", groups=["team"], mode=mode, embedder=embedder)
    repeated = sync_repo(cfg, "fixture", source=source, embedder=embedder)
    assert repeated.files == repeated.embedded == 0 and repeated.chunks == result.chunks


def test_html_only_edit_rebuilds_component_and_leaves_java_cached(indexed, monkeypatch):
    cfg, source, git, repo, _ = indexed
    before = java_hashes(cfg)
    parsed = spy_registry(monkeypatch)
    file = repo / TEMPLATE
    file.write_text(file.read_text().replace("Active owners", "Archived owners"))
    sha = commit(git, "template text only")
    embedder = ScannedEmbedder(cfg, sha)
    result = sync_repo(cfg, "fixture", source=source, embedder=embedder)
    assert set(parsed) == {COMPONENT, TEMPLATE}
    assert result.files == result.embedded == embedder.count == 2
    assert java_hashes(cfg) == before
    assert not any("Language: Java" in text for text in embedder.texts)
    assert any(
        "Archived owners" in text and "Kind: class_outline" in text for text in embedder.texts
    )


def test_transitive_schema_edit_rebuilds_only_referring_api(indexed, monkeypatch):
    cfg, source, git, repo, _ = indexed
    before = java_hashes(cfg)
    parsed = spy_registry(monkeypatch)
    file = repo / SCHEMA
    file.write_text(file.read_text().replace("Active owners", "Archived owners"))
    sha = commit(git, "nested API schema only")
    embedder = ScannedEmbedder(cfg, sha)
    result = sync_repo(cfg, "fixture", source=source, embedder=embedder)
    assert set(parsed) == {API, SCHEMA}
    assert result.files == result.embedded == embedder.count == 1
    assert java_hashes(cfg) == before
    assert not any("Language: Java" in text for text in embedder.texts)
    assert all(
        "Archived owners" in text and "Symbol: api:GET /api/owners" in text
        for text in embedder.texts
    )


@pytest.mark.parametrize("action", ["delete", "rename"])
def test_component_delete_and_rename_retire_units_vectors_and_edges(indexed, action):
    cfg, source, git, repo, _ = indexed
    with psycopg.connect(cfg.db_url) as conn:
        old_ids = [
            row[0]
            for row in conn.execute(
                "SELECT chunk_id FROM kb_chunk WHERE path=%s AND is_current", (COMPONENT,)
            )
        ]
        assert old_ids
        assert conn.execute("SELECT count(*) FROM kb_edge WHERE path=%s", (COMPONENT,)).fetchone()[
            0
        ]
    renamed = "frontend/renamed.component.ts"
    if action == "delete":
        (repo / COMPONENT).unlink()
    else:
        git("mv", COMPONENT, renamed)
    sha = commit(git, action + " component")
    result = sync_repo(cfg, "fixture", source=source, embedder=ScannedEmbedder(cfg, sha))
    assert result.retired == len(old_ids)
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_chunk WHERE chunk_id=ANY(%s) AND is_current", (old_ids,)
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM kb_embedding WHERE chunk_id=ANY(%s) AND is_current",
                (old_ids,),
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute("SELECT count(*) FROM kb_edge WHERE path=%s", (COMPONENT,)).fetchone()[0]
            == 0
        )
        if action == "rename":
            assert conn.execute(
                "SELECT count(*) FROM kb_chunk WHERE path=%s AND is_current", (renamed,)
            ).fetchone()[0] == len(old_ids)
            assert (
                conn.execute(
                    "SELECT count(*) FROM kb_edge WHERE path=%s AND rel='calls_api'", (renamed,)
                ).fetchone()[0]
                == 1
            )


def test_failed_scan_gate_calls_no_parser_or_model_and_keeps_watermark(mixed, monkeypatch):
    cfg, source, git, _ = mixed
    embedder = ScannedEmbedder(cfg, git("rev-parse", "HEAD"))
    parsed = spy_registry(monkeypatch)

    def failed_scan(*args):
        raise ScanError("Synthetic gate failure")

    monkeypatch.setattr("kb.ingest.scan_snapshot", failed_scan)
    with pytest.raises(ScanError, match="Synthetic gate failure"):
        ingest_repo(cfg, "fixture", source=source, embedder=embedder)
    assert not parsed and embedder.count == 0 and embedder.texts == []
    with psycopg.connect(cfg.db_url) as conn:
        assert conn.execute("SELECT last_indexed_sha FROM kb_repo").fetchone()[0] is None
        assert conn.execute("SELECT count(*) FROM kb_chunk").fetchone()[0] == 0


def test_registry_version_change_reparses_safely_and_reuses_all_vectors(indexed, monkeypatch):
    cfg, source, git, _, first = indexed
    parsed = spy_registry(monkeypatch)
    monkeypatch.setattr(TypeScriptChunker, "version", TypeScriptChunker.version + 1)
    embedder = ScannedEmbedder(cfg, git("rev-parse", "HEAD"))
    result = sync_repo(cfg, "fixture", source=source, embedder=embedder)
    assert result.mode == "ingest" and result.commit_sha == first.commit_sha
    assert {"A.java", COMPONENT, TEMPLATE, API, "db/schema.sql", "docs/owners.md"} <= set(parsed)
    assert result.files == first.files and result.chunks == first.chunks
    assert result.embedded == embedder.count == 0
    assert result.reused == result.chunks
    with psycopg.connect(cfg.db_url) as conn:
        assert (
            conn.execute("SELECT chunker_version FROM kb_repo").fetchone()[0] == registry_version()
        )

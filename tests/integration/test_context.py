"""M7 acceptance: merged kb-context rules load as layer 4 and go stale when cited code changes."""

import shutil
import subprocess
from pathlib import Path

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.retrieve.symbols import get_business_context
from kb.source import GitSourceRepo
from kb.sync import sync_repo

pytestmark = pytest.mark.integration
FIXTURES = Path(__file__).parents[1] / "fixtures"
CITED = "java:demo.OwnerService#findOwner(int)"
ITEM = "context:owners:BR-OWNERS-001"
RULE = """---
id: BR-OWNERS-001
type: business_rule
domain: owners
status: draft
confidence: high
cites:
  - {cited}@{commit}
  - table:PUBLIC.OWNERS
generator_model: qwen2.5-coder:14b
prompt_version: rules-v1
---
An owner is looked up by numeric id through the owner repository.
"""


@pytest.fixture
def context_setup(pipeline, tmp_path):  # noqa: F811
    cfg, source, git, repo = pipeline
    cfg.generate.summaries_enabled = False
    (repo / "src").mkdir()
    for name in (
        "Owner",
        "OwnerRepository",
        "AuditedOwnerRepository",
        "OwnerService",
        "OwnerRules",
    ):
        shutil.copyfile(FIXTURES / "graph" / f"{name}.java", repo / "src" / f"{name}.java")
    (repo / "db").mkdir()
    shutil.copyfile(FIXTURES / "sql/schema.sql", repo / "db/schema.sql")
    git("add", ".")
    git("commit", "-m", "code")
    code = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)

    context = tmp_path / "kb-context"
    context.mkdir()

    def cgit(*args, author="Reviewer One"):
        return subprocess.check_output(
            [
                "git",
                "-C",
                str(context),
                "-c",
                f"user.name={author}",
                "-c",
                "user.email=review@example.invalid",
                *args,
            ],
            text=True,
        ).strip()

    cgit("init", "-b", "main")
    (context / "README.md").write_text("Reviewed business context.\n")
    cgit("add", ".")
    cgit("commit", "-m", "init")
    cgit("checkout", "-b", "pack/owners/2026-11-12", author="kb context-pack")
    rules = context / "domains/owners/business-rules"
    rules.mkdir(parents=True)
    (rules / "BR-OWNERS-001-find-owner.md").write_text(
        RULE.format(cited=CITED, commit=code.commit_sha[:7])
    )
    cgit("add", ".")
    cgit("commit", "-m", "draft owners pack", author="kb context-pack")
    cgit("checkout", "main")
    cgit("merge", "--no-ff", "-m", "Merge owners pack", "pack/owners/2026-11-12")
    # A later draft that was never merged must not load.
    cgit("checkout", "-b", "pack/owners/2026-11-13", author="kb context-pack")
    (rules / "BR-OWNERS-002-unmerged.md").write_text(
        RULE.format(cited=CITED, commit=code.commit_sha[:7]).replace("001", "002")
    )
    cgit("add", ".")
    cgit("commit", "-m", "unmerged draft", author="kb context-pack")
    cgit("checkout", "main")
    cgit("remote", "add", "origin", str(context))
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,branch,acl_groups) "
            "VALUES ('kb-context','local','main',ARRAY['team'])"
        )
    ingest_repo(cfg, "kb-context", embedder=CountingEmbedder(), source=GitSourceRepo(context))
    return cfg, source, git, repo


def item_rows(cfg):
    with psycopg.connect(cfg.db_url) as conn:
        return conn.execute(
            "SELECT nkey,layer,status,domain,reviewed_by,generator_model FROM kb_chunk "
            "WHERE repo='kb-context' AND layer=4 AND is_current ORDER BY nkey"
        ).fetchall()


def test_merged_rule_loads_as_verified_layer_4_with_citations(context_setup):
    cfg, *_ = context_setup
    assert item_rows(cfg) == [(ITEM, 4, "verified", "owners", "Reviewer One", "qwen2.5-coder:14b")]
    with psycopg.connect(cfg.db_url) as conn:
        cites = conn.execute(
            "SELECT nkey,length(cited_hash) FROM kb_citation ORDER BY nkey"
        ).fetchall()
        assert cites == [(CITED, 32), ("table:PUBLIC.OWNERS", 32)]
        assert conn.execute(
            "SELECT 1 FROM kb_edge WHERE src_key=%s AND rel='cites' AND dst_key=%s", (ITEM, CITED)
        ).fetchone()
    context = get_business_context(cfg, "owners", groups=["team"])
    assert [item.nkey for item in context.verified] == [ITEM] and context.drafts == []
    assert {c.nkey for c in context.verified[0].citations} == {CITED, "table:PUBLIC.OWNERS"}


def test_unrelated_change_keeps_rule_verified_but_cited_change_marks_it_stale(context_setup):
    cfg, source, git, repo = context_setup
    rules = repo / "src/OwnerRules.java"
    rules.write_text(rules.read_text().replace("value.trim()", "value.strip()"))
    git("commit", "-am", "unrelated change")
    sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert item_rows(cfg)[0][2] == "verified"

    service = repo / "src/OwnerService.java"
    service.write_text(
        service.read_text().replace(
            "return owners.findOwner(id);", "return id < 0 ? null : owners.findOwner(id);"
        )
    )
    git("commit", "-am", "change the cited method")
    sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert item_rows(cfg)[0][2] == "stale"
    context = get_business_context(cfg, "owners", groups=["team"])
    assert context.verified == [] and [item.label for item in context.drafts] == ["stale"]

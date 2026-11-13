"""kb context-pack: drafts land on a branch; merge = review; then layer 4; restale shows diffs."""

import shutil
import subprocess
from datetime import date
from pathlib import Path

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.context_pack import CapabilityDraft, Rule, context_pack, restale
from kb.ingest import ingest_repo
from kb.source import GitSourceRepo
from kb.sync import sync_repo

pytestmark = pytest.mark.integration
FIXTURES = Path(__file__).parents[1] / "fixtures"
CITED = "java:demo.OwnerService#findOwner(int)"
DAY = date(2026, 11, 12)


class FakeGenerator:
    """Deterministic stand-in for the local model: one citable rule, one fabricated cite."""

    def __init__(self):
        self.prompts = []

    def generate(self, prompt, schema):
        assert schema is CapabilityDraft
        self.prompts.append(prompt)
        if f"Key: {CITED}" not in prompt:  # Only the lookup capability yields rules.
            return CapabilityDraft(capability="Other", description="")
        return CapabilityDraft(
            capability="Owner lookup",
            description="Finds owners by id.",
            rules=[
                Rule(
                    statement="An owner is found by its numeric id.",
                    confidence="high",
                    conditions=["The id is known"],
                    outcome="The owner is returned",
                    cites=[CITED, "table:PUBLIC.OWNERS"],
                ),
                Rule(
                    statement="Owners appear to be cached for an hour.",
                    confidence="low",
                    cites=["java:demo.OwnerCache#get(int)"],
                ),
            ],
        )


@pytest.fixture
def packed(pipeline, tmp_path):  # noqa: F811
    cfg, source, git, repo = pipeline
    cfg.generate.summaries_enabled = False
    (repo / "src").mkdir()
    for name in (
        "Owner",
        "OwnerRepository",
        "AuditedOwnerRepository",
        "OwnerService",
        "OwnerRules",
        "OwnerController",
    ):
        shutil.copyfile(FIXTURES / "graph" / f"{name}.java", repo / "src" / f"{name}.java")
    (repo / "db").mkdir()
    shutil.copyfile(FIXTURES / "sql/schema.sql", repo / "db/schema.sql")
    git("add", ".")
    git("commit", "-m", "code")
    ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)

    context = tmp_path / "kb-context"
    (context / "domains/owners").mkdir(parents=True)
    (context / "domains/owners/domain.yaml").write_text(
        "repos: [fixture]\npackages: [demo]\nschemas: [PUBLIC]\n"
    )

    def cgit(*args):
        return subprocess.check_output(
            [
                "git",
                "-C",
                str(context),
                "-c",
                "user.name=Reviewer One",
                "-c",
                "user.email=review@example.invalid",
                *args,
            ],
            text=True,
        ).strip()

    cgit("init", "-b", "main")
    cgit("add", ".")
    cgit("commit", "-m", "owners domain scope")
    cgit("remote", "add", "origin", str(context))
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,branch,acl_groups) VALUES ('kb-context',%s,'main',"
            "ARRAY['team'])",
            (str(context),),
        )
        # Code the context repo's readers cannot see must never become evidence.
        conn.execute(
            "UPDATE kb_chunk SET acl_groups=ARRAY['secret'] WHERE nkey LIKE 'java:demo.OwnerRules%'"
        )
    generator = FakeGenerator()
    result = context_pack(cfg, "owners", generator=generator, today=DAY)
    return cfg, source, git, repo, context, cgit, generator, result


def test_pack_writes_a_reviewable_branch_and_moves_unresolved_rules_to_questions(packed):
    cfg, _, _, _, context, cgit, generator, result = packed
    assert result.branch == "pack/owners/2026-11-12" and result.rules == 1
    assert (
        result.open_questions == 1 and "diff main...pack/owners/2026-11-12" in result.diff_command
    )
    assert cgit("rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert not (context / "domains/owners/business-rules").exists()  # main is untouched
    files = cgit("ls-tree", "-r", "--name-only", result.branch).splitlines()
    rule = next(f for f in files if f.startswith("domains/owners/business-rules/BR-OWNERS-001-"))
    text = cgit("show", f"{result.branch}:{rule}")
    assert "status: draft" in text and "prompt_version: rules-v1" in text
    assert f"- {CITED}@" in text and "- table:PUBLIC.OWNERS@" in text
    questions = cgit("show", f"{result.branch}:domains/owners/open-questions.md")
    assert "cached for an hour" in questions and "java:demo.OwnerCache#get(int)" in questions
    glossary = cgit("show", f"{result.branch}:domains/owners/glossary.md")
    assert "`table:PUBLIC.OWNERS`" in glossary
    prompt = "\n".join(generator.prompts)
    assert "Key: java:demo.OwnerService#findOwner(int)" in prompt
    assert "OwnerRules" not in prompt and "value.trim()" not in prompt  # hidden from readers
    assert context_pack(cfg, "owners", generator=FakeGenerator(), today=DAY).branch == (
        "pack/owners/2026-11-12-2"
    )


def test_entry_point_patterns_narrow_the_inventory(packed):
    from kb.context_pack import _reader, inventory

    cfg = packed[0]
    scope = {"repos": ["fixture"], "packages": ["demo"], "schemas": ["PUBLIC"], "entry_points": []}
    with _reader(cfg, ["team"]) as conn:
        everything = inventory(conn, scope)
        narrowed = inventory(conn, {**scope, "entry_points": ["table:PUBLIC.OWN*"]})
    assert "table:PUBLIC.PETS" in everything and narrowed == ["table:PUBLIC.OWNERS"]


def test_merged_pack_loads_as_layer_4_and_restale_reports_the_cited_change(packed):
    cfg, source, git, repo, context, cgit, _, result = packed
    cgit("merge", "--no-ff", "-m", "Review owners pack", result.branch)
    ingest_repo(cfg, "kb-context", embedder=CountingEmbedder(), source=GitSourceRepo(context))
    with psycopg.connect(cfg.db_url) as conn:
        assert conn.execute(
            "SELECT nkey,layer,status,reviewed_by FROM kb_chunk WHERE repo='kb-context' "
            "AND layer=4 AND is_current"
        ).fetchall() == [("context:owners:BR-OWNERS-001", 4, "verified", "Reviewer One")]
    assert restale(cfg, "owners") == []
    service = repo / "src/OwnerService.java"
    service.write_text(
        service.read_text().replace(
            "return owners.findOwner(id);", "return id < 0 ? null : owners.findOwner(id);"
        )
    )
    git("commit", "-am", "change the cited method")
    sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    report = restale(cfg, "owners", clones={"fixture": repo})
    assert [(r["item"], r["cited"]) for r in report] == [("context:owners:BR-OWNERS-001", CITED)]
    assert "id < 0" in report[0]["diff"]

import shutil
import subprocess
from pathlib import Path

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.retrieve.graph import impact
from kb.source import GitSourceRepo

pytestmark = pytest.mark.integration
FIXTURES = Path(__file__).parents[1] / "fixtures"


def test_impact_crosses_table_java_api_and_angular_with_reader_acl(pipeline):  # noqa: F811
    cfg, source, git, repo = pipeline
    java = repo / "src"
    java.mkdir()
    for file in (FIXTURES / "graph").glob("*.java"):
        shutil.copyfile(file, java / file.name)
    for fixture, path in (
        ("sql/schema.sql", "db/schema.sql"),
        ("openapi/api.yaml", "contracts/api.yaml"),
        ("typescript/owner.service.ts", "src/owner.service.ts"),
    ):
        destination = repo / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURES / fixture, destination)
    git("add", ".")
    git("commit", "-m", "mixed impact corpus")
    result = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    hits = impact(cfg, "table:PUBLIC.OWNERS", groups=["team"], hops=8)
    keys = {hit.nkey for hit in hits}
    assert {
        "table:PUBLIC.OWNERS",
        "java:demo.Owner",
        "java:demo.OwnerRepository",
        "java:demo.OwnerService",
        "java:demo.OwnerController",
        "api:GET /api/owners/{ownerId}",
        "ts:src/owner.service.ts#OwnerService.getOwner",
    } <= keys
    assert all(f"fixture@{result.commit_sha}:" in hit.citation for hit in hits)
    assert impact(cfg, "table:PUBLIC.OWNERS", groups=["public"], hops=8) == []
    assert len(impact(cfg, "table:PUBLIC.OWNERS", groups=["team"], hops=0)) == 1
    assert len(impact(cfg, "table:PUBLIC.OWNERS", groups=["team"], hops=8, rels=[])) == 1

    # Traversal may pass hidden nodes, but never returns their names/citations.
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            "UPDATE kb_chunk SET acl_groups=ARRAY['other'] WHERE nkey='java:demo.OwnerService'"
        )
    visible = impact(cfg, "table:PUBLIC.OWNERS", groups=["team"], hops=8)
    assert not any(hit.nkey == "java:demo.OwnerService" for hit in visible)
    assert "api:GET /api/owners/{ownerId}" in {hit.nkey for hit in visible}


def test_impact_crosses_repos_via_generated_contract_server_alias_and_route_shape(
    pipeline,  # noqa: F811
    tmp_path,
):
    """Real petclinic shape: generated *Api controller, server-prefixed spec, Angular env URL."""
    cfg, source, git, repo = pipeline
    backend, frontend_fixture = FIXTURES / "impact_real/backend", FIXTURES / "impact_real/frontend"
    java = repo / "src"
    java.mkdir()
    for name in (
        "Owner",
        "OwnerRepository",
        "AuditedOwnerRepository",
        "OwnerService",
        "OwnerRules",
    ):
        shutil.copyfile(FIXTURES / "graph" / f"{name}.java", java / f"{name}.java")
    shutil.copyfile(backend / "OwnerRestController.java", java / "OwnerRestController.java")
    (repo / "db").mkdir()
    shutil.copyfile(FIXTURES / "sql/schema.sql", repo / "db/schema.sql")
    shutil.copyfile(backend / "openapi.yml", repo / "openapi.yml")
    git("add", ".")
    git("commit", "-m", "generated contract backend")
    backend_result = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)

    frontend = tmp_path / "frontend-git"
    shutil.copytree(frontend_fixture, frontend)

    def fgit(*args):
        return subprocess.check_output(["git", "-C", str(frontend), *args], text=True).strip()

    fgit("init", "-b", "main")
    fgit("config", "user.email", "fixture@example.invalid")
    fgit("config", "user.name", "Fixture")
    fgit("add", ".")
    fgit("commit", "-m", "angular service")
    fgit("remote", "add", "origin", str(frontend))
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,branch,acl_groups) "
            "VALUES ('frontend','public-frontend','main',ARRAY['team'])"
        )
    frontend_result = ingest_repo(
        cfg, "frontend", embedder=CountingEmbedder(), source=GitSourceRepo(frontend)
    )

    service = "ts:src/app/owners/owner.service.ts#OwnerService.getOwnerById"
    with psycopg.connect(cfg.db_url) as conn:
        edges = set(conn.execute("SELECT src_key,rel,dst_key,repo FROM kb_edge").fetchall())
    assert (
        "java:demo.OwnerRestController#getOwner(Integer)",
        "exposes",
        "api:GET /owners/{ownerId}",
        "fixture",
    ) in edges
    assert (
        "api:GET /petclinic/api/owners/{ownerId}",
        "route_alias",
        "api:GET /owners/{ownerId}",
        "fixture",
    ) in edges
    # The client names its parameter `id`; OpenAPI treats differently named templates as one path.
    assert (service, "calls_api", "api:GET /petclinic/api/owners/{id}", "frontend") in edges

    hits = {hit.nkey: hit for hit in impact(cfg, "table:PUBLIC.OWNERS", groups=["team"], hops=8)}
    assert {
        "table:PUBLIC.OWNERS",
        "java:demo.Owner",
        "java:demo.OwnerRepository",
        "java:demo.OwnerService",
        "java:demo.OwnerRestController#getOwner(Integer)",
        "api:GET /owners/{ownerId}",
        service,
    } <= set(hits)
    assert hits[service].citation.startswith(f"frontend@{frontend_result.commit_sha}:")
    assert hits["api:GET /owners/{ownerId}"].citation.startswith(
        f"fixture@{backend_result.commit_sha}:"
    )
    # Dependents only: a foreign-key table depends on OWNERS; a helper OwnerService calls does not.
    assert "table:PUBLIC.PETS" in hits
    assert "java:demo.OwnerRules#normalize(String)" not in hits
    connected = {
        hit.nkey
        for hit in impact(cfg, "table:PUBLIC.OWNERS", groups=["team"], hops=8, direction="both")
    }
    assert "java:demo.OwnerRules#normalize(String)" in connected
    # The client depends on the table, never the reverse; `both` ignores direction.
    from_client = {hit.nkey for hit in impact(cfg, service, groups=["team"], hops=8)}
    assert "table:PUBLIC.OWNERS" not in from_client
    assert "ts:src/app/owners/owner.service.ts#OwnerService" in from_client
    assert "table:PUBLIC.OWNERS" in {
        hit.nkey for hit in impact(cfg, service, groups=["team"], hops=8, direction="both")
    }
    with pytest.raises(ValueError):
        impact(cfg, service, groups=["team"], direction="sideways")

    # Hiding the frontend repo hides only its rows; the walk may still pass its edges.
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute("UPDATE kb_chunk SET acl_groups=ARRAY['other'] WHERE repo='frontend'")
    visible = {hit.nkey for hit in impact(cfg, "table:PUBLIC.OWNERS", groups=["team"], hops=8)}
    assert service not in visible and "api:GET /owners/{ownerId}" in visible

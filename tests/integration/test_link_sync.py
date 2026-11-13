"""Cross-file link ownership: editing a dependency re-derives edges owned by other files."""

import shutil
from pathlib import Path

import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.parse.registry import ParserRegistry
from kb.sync import sync_repo

pytestmark = pytest.mark.integration
FIXTURES = Path(__file__).parents[1] / "fixtures"
SERVICE = "frontend/src/app/owners/owner.service.ts"
ENVIRONMENT = "frontend/src/environments/environment.ts"
CONTROLLER = "src/OwnerRestController.java"
API = "openapi.yml"
SERVICE_KEY = f"ts:{SERVICE}#OwnerService.getOwnerById"
EXPOSES = (
    "java:demo.OwnerRestController#getOwner(Integer)",
    "api:GET /owners/{ownerId}",
    CONTROLLER,
)


def edges(config, rel):
    with psycopg.connect(config.db_url) as conn:
        return set(
            conn.execute("SELECT src_key,dst_key,path FROM kb_edge WHERE rel=%s", (rel,)).fetchall()
        )


def commit(git, message):
    git("add", ".")
    git("commit", "-m", message)


def parsed_paths(monkeypatch):
    original, paths = ParserRegistry.parse, []

    def traced(self, repo, path, text, sha):
        paths.append(path)
        return original(self, repo, path, text, sha)

    monkeypatch.setattr(ParserRegistry, "parse", traced)
    return paths


@pytest.fixture
def linked(pipeline):  # noqa: F811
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
    backend = FIXTURES / "impact_real/backend"
    shutil.copyfile(backend / "OwnerRestController.java", repo / CONTROLLER)
    shutil.copyfile(backend / "openapi.yml", repo / API)
    shutil.copytree(FIXTURES / "impact_real/frontend", repo / "frontend")
    commit(git, "linked backend and frontend")
    ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    return cfg, source, git, repo


def test_environment_edit_rederives_only_the_dependent_service_links(linked, monkeypatch):
    cfg, source, git, repo = linked
    assert edges(cfg, "calls_api") == {(SERVICE_KEY, "api:GET /petclinic/api/owners/{id}", SERVICE)}
    parsed = parsed_paths(monkeypatch)
    environment = repo / ENVIRONMENT
    environment.write_text(environment.read_text().replace("/petclinic/api/", "/clinic/v1/"))
    commit(git, "move the API base path")
    embedder = CountingEmbedder()
    sync_repo(cfg, "fixture", source=source, embedder=embedder)
    assert set(parsed) == {ENVIRONMENT, SERVICE}
    assert embedder.count == 0  # Only links changed; no chunk content did.
    assert edges(cfg, "calls_api") == {(SERVICE_KEY, "api:GET /clinic/v1/owners/{id}", SERVICE)}
    assert EXPOSES in edges(cfg, "exposes")


def test_contract_edit_rederives_the_unchanged_controller_exposes_edge(linked, monkeypatch):
    cfg, source, git, repo = linked
    assert EXPOSES in edges(cfg, "exposes")
    parsed = parsed_paths(monkeypatch)
    api = repo / API
    api.write_text(api.read_text().replace("operationId: getOwner", "operationId: fetchOwner"))
    commit(git, "rename the operation")
    sync_repo(cfg, "fixture", source=source, embedder=CountingEmbedder())
    assert set(parsed) == {API, CONTROLLER}
    assert EXPOSES not in edges(cfg, "exposes")
    assert ("api:GET /petclinic/api/owners/{ownerId}", "api:GET /owners/{ownerId}", API) in edges(
        cfg, "route_alias"
    )
    # The service edge is owned by an untouched file and survives unchanged.
    assert (SERVICE_KEY, "api:GET /petclinic/api/owners/{id}", SERVICE) in edges(cfg, "calls_api")

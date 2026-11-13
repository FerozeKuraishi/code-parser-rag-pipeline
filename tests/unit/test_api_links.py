from pathlib import Path

import pytest

from kb.parse.api_links import extract_api_links
from kb.parse.java import JavaChunker
from kb.parse.openapi import OpenAPIChunker

FIXTURES = Path(__file__).parents[1] / "fixtures" / "api_links"
JAVA = "src/OwnerController.java"
API = "api/petclinic.yaml"


def inputs(java=None, api=None, repo="demo"):
    documents = {
        JAVA: java or (FIXTURES / "OwnerController.java").read_text(),
        API: api or (FIXTURES / "petclinic.yaml").read_text(),
    }
    chunks = JavaChunker().parse(repo, JAVA, documents[JAVA], "sha")[0]
    chunks += OpenAPIChunker().parse(repo, API, documents[API], "sha")[0]
    return documents, chunks


def relations(edges):
    return {(edge.src_key, edge.rel, edge.dst_key, edge.path) for edge in edges}


def test_generated_interface_binding_and_literal_server_alias():
    documents, chunks = inputs()
    edges, dependencies = extract_api_links("demo", documents, chunks, {JAVA, API})
    assert relations(edges) == {
        (
            "java:example.rest.OwnerController#getOwner(Integer)",
            "exposes",
            "api:GET /owners/{ownerId}",
            JAVA,
        ),
        (
            "api:GET /petclinic/api/owners/{ownerId}",
            "route_alias",
            "api:GET /owners/{ownerId}",
            API,
        ),
    }
    assert dependencies == {JAVA: {API}}
    assert all(edge.repo == "demo" for edge in edges)


def test_only_changed_owners_emit_edges_and_unchanged_contract_is_dependency():
    documents, chunks = inputs()
    java_edges, dependencies = extract_api_links("demo", documents, chunks, {JAVA})
    assert {edge.path for edge in java_edges} == {JAVA}
    assert dependencies == {JAVA: {API}}
    api_edges, _ = extract_api_links("demo", documents, chunks, {API})
    assert {edge.path for edge in api_edges} == {API}


def test_duplicate_operation_ids_are_ambiguous_but_keep_dependency():
    raw = (FIXTURES / "petclinic.yaml").read_text()
    raw += (
        "\n  /owners/other:\n    get:\n      operationId: getOwner\n"
        "      tags: [owners]\n      responses: {'200': {description: Other}}\n"
    )
    documents, chunks = inputs(api=raw)
    edges, dependencies = extract_api_links("demo", documents, chunks, {JAVA})
    assert edges == []
    assert dependencies == {JAVA: {API}}


@pytest.mark.parametrize(
    "mutation",
    [
        lambda text: text.replace("implements OwnersApi", ""),
        lambda text: text.replace("@Override", ""),
        lambda text: text.replace("@RestController", ""),
        lambda text: text.replace("example.rest.api.OwnersApi", "example.lookalike.OwnersApi"),
        lambda text: text.replace(
            "org.springframework.web.bind.annotation.RestController", "example.RestController"
        ),
        lambda text: text.replace('"/api"', '"${api.base}"'),
    ],
)
def test_unrelated_or_dynamic_or_lookalike_controller_does_not_bind(mutation):
    raw = (FIXTURES / "OwnerController.java").read_text()
    documents, chunks = inputs(java=mutation(raw))
    edges, _ = extract_api_links("demo", documents, chunks, {JAVA})
    assert edges == []


@pytest.mark.parametrize(
    "url",
    [
        "http://{host}/api",
        "http://localhost/${base}",
        "http://localhost/%7Bbase%7D",
        "relative/api",
        "https://localhost/api?version=1",
    ],
)
def test_dynamic_or_unresolved_server_does_not_emit_alias(url):
    raw = (
        (FIXTURES / "petclinic.yaml")
        .read_text()
        .replace("http://localhost:9966/petclinic/api", url)
    )
    documents, chunks = inputs(api=raw)
    edges, _ = extract_api_links("demo", documents, chunks, {API})
    assert edges == []


def test_repository_isolation_and_unindexed_contract_metadata():
    documents, chunks = inputs(repo="other")
    assert extract_api_links("demo", documents, chunks, {JAVA, API}) == ([], {})
    documents, chunks = inputs()
    chunks = [chunk for chunk in chunks if chunk.path != API]
    assert extract_api_links("demo", documents, chunks, {JAVA, API}) == ([], {})


def test_fqn_interface_and_overloaded_same_arity_ambiguity():
    raw = (
        (FIXTURES / "OwnerController.java")
        .read_text()
        .replace("implements OwnersApi", "implements example.rest.api.OwnersApi")
    )
    documents, chunks = inputs(java=raw)
    edges, _ = extract_api_links("demo", documents, chunks, {JAVA})
    assert len(edges) == 1
    raw = raw.replace(
        "\n}", '\n @Override public String getOwner(String ownerId) { return "other"; }\n}'
    )
    documents, chunks = inputs(java=raw)
    edges, dependencies = extract_api_links("demo", documents, chunks, {JAVA})
    assert edges == []
    assert dependencies == {JAVA: {API}}

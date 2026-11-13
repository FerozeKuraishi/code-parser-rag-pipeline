from collections import defaultdict, deque
from pathlib import Path

import pytest

from kb.parse.java import JavaChunker
from kb.parse.java_links import extract_edges

FIXTURES = Path(__file__).parents[1] / "fixtures/graph"
SOURCES = {
    "src/demo/Owner.java": "Owner.java",
    "src/demo/AuditedOwnerRepository.java": "AuditedOwnerRepository.java",
    "src/demo/OwnerRepository.java": "OwnerRepository.java",
    "src/demo/OwnerRepositoryAdapter.java": "OwnerRepositoryAdapter.java",
    "src/demo/OwnerService.java": "OwnerService.java",
    "src/demo/OwnerRules.java": "OwnerRules.java",
    "src/demo/OwnerController.java": "OwnerController.java",
    "src/other/Owner.java": "OtherOwner.java",
    "src/client/OwnerClient.java": "OwnerClient.java",
    "src/client/UnknownOwnerClient.java": "UnknownOwnerClient.java",
    "src/demo/OwnerFormatter.java": "OwnerFormatter.java",
    "src/demo/FormattingClient.java": "FormattingClient.java",
    "src/demo/Noise.java": "Noise.java",
    "src/demo/OwnerEvents.java": "OwnerEvents.java",
}


@pytest.fixture
def staged_sources():
    sources = {path: (FIXTURES / fixture).read_text() for path, fixture in SOURCES.items()}
    chunker = JavaChunker()
    chunks = [
        chunk
        for path, text in sources.items()
        for chunk in chunker.parse("demo", path, text, "fixture-sha")[0]
    ]
    return sources, chunks


def triples(edges):
    return {(edge.src_key, edge.rel, edge.dst_key) for edge in edges}


def links_for(staged_sources, filename):
    sources, chunks = staged_sources
    path = next(path for path, fixture in SOURCES.items() if fixture == filename)
    return extract_edges("demo", path, sources[path], chunks)


def all_links(staged_sources):
    sources, chunks = staged_sources
    return [
        edge for path, text in sources.items() for edge in extract_edges("demo", path, text, chunks)
    ]


def extra_links(staged_sources, fixture, *, extra_chunks=()):
    _, chunks = staged_sources
    text = (FIXTURES / fixture).read_text()
    path = "src/review/" + fixture
    current = JavaChunker().parse("demo", path, text, "review-sha")[0]
    return extract_edges("demo", path, text, chunks + current + list(extra_chunks))


def test_entity_table_repository_generic_and_implements_links(staged_sources):
    entity = triples(links_for(staged_sources, "Owner.java"))
    assert any(
        src == "java:demo.Owner"
        and dst == "table:PUBLIC.OWNERS"
        and rel in {"reads", "writes", "uses_type"}
        for src, rel, dst in entity
    )
    repository = triples(links_for(staged_sources, "OwnerRepository.java"))
    assert ("java:demo.OwnerRepository", "uses_type", "java:demo.Owner") in repository
    adapter = triples(links_for(staged_sources, "OwnerRepositoryAdapter.java"))
    assert (
        "java:demo.OwnerRepositoryAdapter",
        "implements",
        "java:demo.AuditedOwnerRepository",
    ) in adapter


def test_declared_members_safe_instance_static_calls_and_api_path(staged_sources):
    service = triples(links_for(staged_sources, "OwnerService.java"))
    assert (
        "java:demo.OwnerService",
        "contains",
        "java:demo.OwnerService#findOwner(int)",
    ) in service
    assert ("java:demo.OwnerService", "uses_type", "java:demo.OwnerRepository") in service
    assert (
        "java:demo.OwnerService#findOwner(int)",
        "calls",
        "java:demo.OwnerRepository#findOwner(int)",
    ) in service
    assert (
        "java:demo.OwnerService#normalizedName(String)",
        "calls",
        "java:demo.OwnerRules#normalize(String)",
    ) in service
    controller = triples(links_for(staged_sources, "OwnerController.java"))
    assert ("java:demo.OwnerController", "uses_type", "java:demo.OwnerService") in controller
    assert (
        "java:demo.OwnerController#getOwner(int)",
        "calls",
        "java:demo.OwnerService#findOwner(int)",
    ) in controller
    assert (
        "java:demo.OwnerController#getOwner(int)",
        "exposes",
        "api:GET /api/owners/{ownerId}",
    ) in controller


def test_same_package_and_explicit_import_precede_global_simple_names(staged_sources):
    local = triples(links_for(staged_sources, "OwnerRepository.java"))
    imported = triples(links_for(staged_sources, "OwnerClient.java"))
    unknown = triples(links_for(staged_sources, "UnknownOwnerClient.java"))
    assert ("java:demo.OwnerRepository", "uses_type", "java:demo.Owner") in local
    assert ("java:client.OwnerClient", "uses_type", "java:other.Owner") in imported
    assert not any(dst == "java:demo.Owner" for _, _, dst in imported)
    assert not any(dst in {"java:demo.Owner", "java:other.Owner"} for _, _, dst in unknown)


def test_same_name_same_arity_overloads_are_not_guessed(staged_sources):
    # Both candidates are valid staged methods. This build's name/arity resolver
    # deliberately does not infer argument types to choose the String overload.
    _, chunks = staged_sources
    assert {"java:demo.OwnerFormatter#format(String)", "java:demo.OwnerFormatter#format(int)"} <= {
        chunk.nkey for chunk in chunks
    }
    edges = links_for(staged_sources, "FormattingClient.java")
    assert not any(
        edge.rel == "calls" and edge.dst_key.startswith("java:demo.OwnerFormatter#format")
        for edge in edges
    )


def test_annotation_and_call_text_inside_comments_and_strings_is_not_code(staged_sources):
    edges = links_for(staged_sources, "Noise.java")
    assert not any(
        edge.rel in {"calls", "exposes", "consumes", "produces", "reads", "writes"}
        for edge in edges
    )


def test_static_kafka_topics_are_linked_but_placeholders_and_variables_are_not(staged_sources):
    edges = triples(links_for(staged_sources, "OwnerEvents.java"))
    assert ("java:demo.OwnerEvents#receive(Owner)", "consumes", "topic:owner.changed") in edges
    assert ("java:demo.OwnerEvents#receive(Owner)", "produces", "topic:owner.saved") in edges
    assert not any(
        rel == "consumes" and src.endswith("#configuredTopic(Owner)") for src, rel, _ in edges
    )
    assert not any(
        rel == "produces" and src.endswith("#dynamicTopic(String,Owner)") for src, rel, _ in edges
    )


def test_links_are_deduplicated_owned_by_source_and_stable_on_line_shifts(staged_sources):
    sources, chunks = staged_sources
    edges = all_links(staged_sources)
    assert len(edges) == len({(e.src_key, e.rel, e.dst_key, e.repo, e.path) for e in edges})
    assert all(edge.repo == "demo" and edge.path in sources for edge in edges)
    shifted_chunks = [
        chunk
        for path, text in sources.items()
        for chunk in JavaChunker().parse("demo", path, "\n\n" + text, "new-sha")[0]
    ]
    shifted = [
        edge
        for path, text in sources.items()
        for edge in extract_edges("demo", path, "\n\n" + text, shifted_chunks)
    ]
    assert triples(edges) == triples(shifted)


def test_other_repo_chunks_at_same_path_do_not_become_current_file_sources(staged_sources):
    sources, chunks = staged_sources
    path = "src/demo/OwnerService.java"
    foreign = JavaChunker().parse(
        "external",
        path,
        "package foreign; public class Ghost { public void run() {} }",
        "external-sha",
    )[0]
    expected = extract_edges("demo", path, sources[path], chunks)
    actual = extract_edges("demo", path, sources[path], chunks + foreign)
    assert triples(actual) == triples(expected)
    assert not any(edge.src_key.startswith("java:foreign.") for edge in actual)


def test_table_to_rest_contract_chain_is_traversable(staged_sources):
    edges = all_links(staged_sources)
    graph = defaultdict(set)
    for edge in edges:
        graph[edge.src_key].add(edge.dst_key)
        graph[edge.dst_key].add(edge.src_key)
    start = "table:PUBLIC.OWNERS"
    seen, queue = {start}, deque([(start, 0)])
    while queue:
        key, depth = queue.popleft()
        if depth >= 8:
            continue
        for target in graph[key] - seen:
            seen.add(target)
            queue.append((target, depth + 1))
    assert {
        "java:demo.Owner",
        "java:demo.OwnerRepository",
        "java:demo.OwnerService",
        "java:demo.OwnerController",
        "api:GET /api/owners/{ownerId}",
    } <= seen


@pytest.mark.parametrize(
    "imports,expected",
    [("import other.Owner;", "java:other.Owner"), ("import other.*;", "java:demo.Owner")],
)
def test_type_resolution_uses_java_import_precedence(staged_sources, imports, expected):
    _, chunks = staged_sources
    text = f"package demo; {imports} class Precedence {{ private Owner owner; }}"
    path = "src/demo/Precedence.java"
    current = JavaChunker().parse("demo", path, text, "review-sha")[0]
    edges = triples(extract_edges("demo", path, text, chunks + current))
    assert ("java:demo.Precedence", "uses_type", expected) in edges
    assert not any(
        dst != expected and dst.endswith(".Owner") for _, rel, dst in edges if rel == "uses_type"
    )


def test_fully_qualified_type_does_not_also_resolve_its_short_name(staged_sources):
    _, chunks = staged_sources
    text = "package demo; class QualifiedOwner { private other.Owner owner; }"
    path = "src/demo/QualifiedOwner.java"
    current = JavaChunker().parse("demo", path, text, "review-sha")[0]
    edges = triples(extract_edges("demo", path, text, chunks + current))
    assert ("java:demo.QualifiedOwner", "uses_type", "java:other.Owner") in edges
    assert ("java:demo.QualifiedOwner", "uses_type", "java:demo.Owner") not in edges


def test_generic_entity_argument_is_not_a_superinterface(staged_sources):
    repository = triples(links_for(staged_sources, "OwnerRepository.java"))
    assert ("java:demo.OwnerRepository", "uses_type", "java:demo.Owner") in repository
    assert ("java:demo.OwnerRepository", "implements", "java:demo.Owner") not in repository


def test_unresolved_annotation_expressions_do_not_create_partial_targets(staged_sources):
    edges = extra_links(staged_sources, "DynamicMappings.java")
    assert not any(edge.rel in {"reads", "writes", "exposes", "consumes"} for edge in edges)


def test_custom_framework_lookalikes_are_not_spring_jpa_or_kafka(staged_sources):
    edges = extra_links(staged_sources, "FrameworkLookalikes.java")
    assert not any(
        edge.rel in {"reads", "writes", "exposes", "consumes", "produces"} for edge in edges
    )


def test_qualified_this_receiver_ignores_shadowing_parameter(staged_sources):
    edges = triples(extra_links(staged_sources, "ShadowedBindings.java"))
    assert (
        "java:demo.ShadowedService#find(OwnerService)",
        "calls",
        "java:demo.OwnerRepository#findOwner(int)",
    ) in edges
    assert (
        "java:demo.ShadowedService#find(OwnerService)",
        "calls",
        "java:demo.OwnerService#findOwner(int)",
    ) not in edges


def test_nested_class_calls_are_not_attributed_to_enclosing_method(staged_sources):
    edges = extra_links(staged_sources, "ShadowedBindings.java")
    assert not any(
        edge.src_key == "java:demo.ShadowedService#task()" and edge.rel == "calls" for edge in edges
    )


def test_field_value_and_configuration_properties_link_only_same_repo_config(staged_sources):
    from kb.parse.config import ConfigChunker

    text = "owner:\n  features:\n    enabled: true\n  notifications:\n    enabled: false\n"
    local = ConfigChunker().parse("demo", "application.yml", text, "config-sha")[0]
    external = ConfigChunker().parse("external", "application.yml", text, "external-sha")[0]
    edges = triples(
        extra_links(staged_sources, "OwnerSettings.java", extra_chunks=local + external)
    )
    key = "config:demo:default:owner"
    assert (key, "configures", "java:demo.OwnerSettings") in edges
    assert (key, "configures", "java:demo.OwnerNotifications") in edges
    assert not any(src.startswith("config:external:") for src, _, _ in edges)


def test_literal_path_arrays_concatenations_and_request_method_enums(staged_sources):
    _, chunks = staged_sources
    text = """package demo;
import org.springframework.web.bind.annotation.*;
@RequestMapping("/api")
class LiteralMappings {
  @RequestMapping(path={"/owners","/pets"}, method={RequestMethod.GET,RequestMethod.HEAD})
  String listed() { return "ok"; }
  @GetMapping("/own" + "ers")
  String concatenated() { return "ok"; }
  @GetMapping({"/known", External.PREFIX + "/unknown"})
  String partialArray() { return "ok"; }
}
"""
    path = "src/demo/LiteralMappings.java"
    current = JavaChunker().parse("demo", path, text, "review-sha")[0]
    edges = triples(extract_edges("demo", path, text, chunks + current))
    assert {dst for src, rel, dst in edges if rel == "exposes" and "#listed()" in src} == {
        "api:GET /api/owners",
        "api:HEAD /api/owners",
        "api:GET /api/pets",
        "api:HEAD /api/pets",
    }
    assert ("java:demo.LiteralMappings#concatenated()", "exposes", "api:GET /api/owners") in edges
    assert {dst for src, rel, dst in edges if rel == "exposes" and "#partialArray()" in src} == {
        "api:GET /api/known",
    }


def test_quoted_jpa_table_mapping_matches_ddl_natural_key(staged_sources):
    from kb.parse.ddl import DDLChunker

    _, chunks = staged_sources
    tables = DDLChunker().parse(
        "demo", "schema.sql", 'CREATE TABLE "OwnerLedger" (id INTEGER);', "ddl-sha"
    )[0]
    text = 'package demo; @jakarta.persistence.Table(name="\\"OwnerLedger\\"") class Ledger {}'
    path = "src/demo/Ledger.java"
    current = JavaChunker().parse("demo", path, text, "review-sha")[0]
    edges = triples(extract_edges("demo", path, text, chunks + current + tables))
    assert ("java:demo.Ledger", "reads", tables[0].nkey) in edges

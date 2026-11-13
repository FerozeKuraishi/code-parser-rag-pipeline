import json
from pathlib import Path

import pytest
import yaml

from kb.config import Chunking
from kb.models import Chunk
from kb.parse.java import OversizeUnitError
from kb.parse.openapi import OpenAPIChunker
from kb.tokens import token_count

FIXTURES = Path(__file__).parents[1] / "fixtures/openapi"


def document(schema, *, components=None):
    doc = {
        "openapi": "3.0.3",
        "info": {"title": "Owners", "version": "1.0"},
        "paths": {
            "/owners/{id}": {
                "parameters": [
                    {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}
                ],
                "get": {
                    "responses": {
                        "200": {
                            "description": "Owner",
                            "content": {"application/json": {"schema": schema}},
                        }
                    }
                },
            }
        },
    }
    if components is not None:
        doc["components"] = {"schemas": components}
    return yaml.safe_dump(doc, sort_keys=False)


def operation(text, *, path="api.yaml", documents=None):
    chunks, _ = OpenAPIChunker(documents=documents).parse("demo", path, text, "abc")
    return next(chunk for chunk in chunks if chunk.artifact_kind == "operation")


def test_operation_and_overview_resolve_local_schema_with_source_bounds():
    text = (FIXTURES / "api.yaml").read_text()
    chunks, _ = OpenAPIChunker().parse("demo", "api.yaml", text, "abc")
    assert {chunk.artifact_kind for chunk in chunks} == {"operation", "api_overview"}
    op = next(chunk for chunk in chunks if chunk.artifact_kind == "operation")
    assert op.nkey == "api:GET /api/owners/{ownerId}"
    assert "telephone" in op.content and "^[0-9]{10}$" in op.content
    assert 1 < op.start_line <= 5 and op.end_line == len(text.splitlines())
    overview = next(chunk for chunk in chunks if chunk.artifact_kind == "api_overview")
    assert "telephone" not in overview.content
    shifted, _ = OpenAPIChunker().parse("demo", "api.yaml", "\n" + text, "new")
    assert [(c.chunk_id, c.content_hash) for c in chunks] == [
        (c.chunk_id, c.content_hash) for c in shifted
    ]


def test_no_ref_operation_keeps_its_own_source_range():
    text = (
        "openapi: 3.0.3\ninfo: {title: X, version: '1'}\npaths:\n  /owners:\n"
        "    get:\n      summary: Owner lookup\n      responses: {}\n"
        "components:\n  schemas: {}\n"
    )
    op = operation(text)
    assert op.start_line == 5 and op.end_line == 7


def test_external_refs_use_only_mapping_and_include_source_provenance(monkeypatch):
    def never_fetch(*args, **kwargs):
        raise AssertionError("Network access is forbidden")

    monkeypatch.setattr("urllib.request.urlopen", never_fetch)
    text = document({"$ref": "../schemas/owner.yaml#/Owner"})
    external = "Owner:\n  type: object\n  properties:\n    telephone: {type: string}\n"
    op = operation(text, path="spec/api.yaml", documents={"schemas/owner.yaml": external})
    payload = yaml.safe_load(op.content)
    assert "telephone" in op.content
    assert payload["path_parameters"][0]["name"] == "id"
    assert {"path": "schemas/owner.yaml", "pointer": "#/Owner"} in payload["references"]


@pytest.mark.parametrize(
    "ref",
    [
        "https://private.example/schema.json",
        "http://private.example/a",
        "//private.example/a",
        "http%3A%2F%2Fprivate.example/schema.json",
        "/schema.json",
        "file:///kb-snapshot/schema.json",
        "../../private.json",
        "%2e%2e/%2e%2e/private.json",
        "schema.json?token=private#/Owner",
        "C:\\private.json",
    ],
)
def test_unsafe_refs_are_refused_without_fetch_or_uri_disclosure(monkeypatch, ref):
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *args, **kwargs: pytest.fail("Fetched URI")
    )
    with pytest.raises(ValueError) as exc:
        operation(document({"$ref": ref}), path="spec/api.yaml")
    assert "private" not in str(exc.value) and ref not in str(exc.value)


@pytest.mark.parametrize("ref", ["missing.yaml#/Owner", "#/components/schemas/Missing"])
def test_missing_refs_fail_sanitized(ref):
    with pytest.raises(ValueError) as exc:
        operation(document({"$ref": ref}))
    assert "Missing" not in str(exc.value) and "missing.yaml" not in str(exc.value)


def test_recursive_schema_and_direct_ref_cycle_remain_bounded():
    schema = {"type": "object", "properties": {"child": {"$ref": "#/components/schemas/Owner"}}}
    recursive = operation(
        document({"$ref": "#/components/schemas/Owner"}, components={"Owner": schema})
    )
    payload = yaml.safe_load(recursive.content)
    result = payload["operation"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert result["properties"]["child"] == {"$ref": "#/components/schemas/Owner"}
    cycle = {"A": {"$ref": "#/components/schemas/B"}, "B": {"$ref": "#/components/schemas/A"}}
    assert (
        "$ref" in operation(document({"$ref": "#/components/schemas/A"}, components=cycle)).content
    )


def test_reference_siblings_and_literal_differences_are_preserved():
    schema = {"$ref": "#/components/schemas/Owner", "description": "keep  two spaces"}
    text = document(schema, components={"Owner": {"type": "object", "description": "base"}})
    first = operation(text)
    assert "keep  two spaces" in first.content
    assert operation(text.replace("keep  two", "keep two")).content_hash != first.content_hash
    reformatted = json.dumps(yaml.safe_load(text), indent=4)
    assert operation(reformatted).content_hash == first.content_hash


def test_path_item_reference_keeps_shared_parameters_and_method_origin():
    root = (
        "openapi: 3.0.3\ninfo: {title: Owners, version: '1'}\npaths:\n"
        "  /owners:\n    $ref: ./paths.yaml#/Owners\n"
    )
    paths = (
        "Owners:\n  parameters:\n"
        "    - {name: limit, in: query, schema: {type: integer}}\n"
        "  get:\n    responses: {}\n  post:\n    responses: {}\n"
    )
    chunks, _ = OpenAPIChunker(documents={"paths.yaml": paths}).parse(
        "demo", "api.yaml", root, "abc"
    )
    operations = [chunk for chunk in chunks if chunk.artifact_kind == "operation"]
    assert {chunk.nkey for chunk in operations} == {"api:GET /owners", "api:POST /owners"}
    assert all(
        yaml.safe_load(chunk.content)["path_parameters"][0]["name"] == "limit"
        for chunk in operations
    )
    assert all(chunk.start_line == 4 and chunk.end_line == 5 for chunk in operations)


def test_json_pointer_escape_and_numeric_yaml_response_key():
    components = {"a/b~c": {"type": "string"}}
    text = document({"$ref": "#/components/schemas/a~1b~0c"}, components=components)
    assert "type: string" in operation(text).content
    nested = {"type": "object"}
    for _ in range(70):
        nested = {"child": nested}
    with pytest.raises(ValueError):
        operation(document(nested))


def test_transitive_dependencies_are_reported_and_reset_each_parse():
    docs = {
        "schemas/owner.yaml": (
            "Owner: {type: object, properties: {account: {$ref: 'common.yaml#/Account'}}}"
        ),
        "schemas/common.yaml": "Account: {type: string}\n",
        "unused.yaml": "unused: true\n",
    }
    parser = OpenAPIChunker(documents=docs)
    parser.parse("demo", "spec/api.yaml", document({"$ref": "../schemas/owner.yaml#/Owner"}), "abc")
    assert parser.dependencies == {"schemas/owner.yaml", "schemas/common.yaml"}
    parser.parse("demo", "api.yaml", document({"type": "string"}), "abc")
    assert parser.dependencies == set()


@pytest.mark.parametrize(
    "text",
    [
        "openapi: [broken",
        "openapi: 3.0.3\npaths: scalar\n",
        document({"$ref": 42}),
        "openapi: 3.0.3\ncomponents: &cycle {again: *cycle}\npaths: {}\n",
        "openapi: true\npaths: {}\n",
        "openapi: 3.0.3\npaths: {}\npaths: scalar\n",
    ],
)
def test_malformed_documents_or_yaml_alias_cycles_fail_sanitized(text):
    with pytest.raises(ValueError) as exc:
        OpenAPIChunker().parse("demo", "api.yaml", text, "abc")
    assert "broken" not in str(exc.value)


def test_exclusions_and_oversized_operation_fail_without_truncation():
    parser = OpenAPIChunker(Chunking(target_min=1, target_max=20, hard_max=80))
    assert not parser.matches("target/api.yaml")
    assert parser.parse("demo", "api.yaml", "# Generated by fixture\nopenapi: 3.0.3", "abc") == (
        [],
        [],
    )
    with pytest.raises(OversizeUnitError):
        parser.parse("demo", "api.yaml", document({"description": "long text " * 300}), "abc")


def reconstruct(parts):
    """Rebuild the exact payload using only split contents, including container types."""
    values = {}
    for part in parts:
        payload = yaml.safe_load(part.content)
        for pointer, kind in payload["containers"].items():
            values.setdefault(pointer, [] if kind == "array" else {})
        for fragment in payload["fragments"]:
            assert fragment["pointer"] not in values
            values[fragment["pointer"]] = fragment["value"]
    for pointer in sorted(values, key=lambda key: (key.count("/"), key), reverse=True):
        if pointer == "#":
            continue
        parent, name = pointer.rsplit("/", 1)
        name = name.replace("~1", "/").replace("~0", "~")
        container = values[parent]
        if isinstance(container, list):
            index = int(name)
            while len(container) <= index:
                container.append(None)
            container[index] = values[pointer]
        else:
            container[name] = values[pointer]
    return values["#"]


def test_large_operation_splits_complete_subtrees_and_reconstructs_every_value():
    text = (FIXTURES / "oversized.yaml").read_text()
    whole, _ = OpenAPIChunker(Chunking(hard_max=10_000)).parse("demo", "api.yaml", text, "abc")
    expected = next(chunk for chunk in whole if chunk.artifact_kind == "operation")
    parser = OpenAPIChunker(Chunking(target_min=100, target_max=250, hard_max=400))
    chunks, _ = parser.parse("demo", "api.yaml", text, "abc")
    parts = [chunk for chunk in chunks if chunk.artifact_kind == "operation"]
    assert len(parts) > 1
    assert {chunk.nkey for chunk in parts} == {expected.nkey}
    assert [chunk.part for chunk in parts] == list(range(1, len(parts) + 1))
    assert len({chunk.chunk_id for chunk in parts}) == len(parts)
    assert reconstruct(parts) == yaml.safe_load(expected.content)
    for part in parts:
        payload = yaml.safe_load(part.content)
        assert payload["method"] == "GET" and payload["path"] == "/records"
        assert payload["operationId"] == "findRecords"
        assert payload["tags"] == ["records", "search"]
        assert payload["references"] == yaml.safe_load(expected.content)["references"]
        assert (part.start_line, part.end_line) == (expected.start_line, expected.end_line)
        assert token_count(part.embed_text) <= 400
    shifted, _ = parser.parse("demo", "api.yaml", "\n" + text, "new")
    reformatted, _ = parser.parse("demo", "api.yaml", json.dumps(yaml.safe_load(text)), "new")
    assert (
        [(c.chunk_id, c.content_hash) for c in chunks]
        == [(c.chunk_id, c.content_hash) for c in shifted]
        == [(c.chunk_id, c.content_hash) for c in reformatted]
    )


def test_large_overview_and_array_split_preserve_every_route_and_index():
    doc = {
        "openapi": "3.0.3",
        "info": {"title": "Many routes", "version": "1"},
        "paths": {f"/record-{index}": {"get": {"responses": {}}} for index in range(75)},
    }
    parser = OpenAPIChunker(Chunking(target_min=100, target_max=200, hard_max=350))
    chunks, _ = parser.parse("demo", "api.yaml", yaml.safe_dump(doc), "abc")
    overview = [chunk for chunk in chunks if chunk.artifact_kind == "api_overview"]
    assert len(overview) > 1
    assert reconstruct(overview) == {
        "info": doc["info"],
        "paths": {route: ["GET"] for route in doc["paths"]},
    }
    assert all(token_count(chunk.embed_text) <= 350 for chunk in chunks)
    schema = {"enum": [f"distinct literal value {index}" for index in range(100)]}
    chunks, _ = parser.parse("demo", "api.yaml", document(schema), "abc")
    parts = [chunk for chunk in chunks if chunk.artifact_kind == "operation"]
    expected = yaml.safe_load(operation(document(schema)).content)
    assert reconstruct(parts) == expected


def test_split_units_still_reject_indivisible_scalar_and_oversized_context():
    parser = OpenAPIChunker(Chunking(target_min=100, target_max=250, hard_max=400))
    with pytest.raises(OversizeUnitError, match="subtree or repeated context"):
        parser.parse(
            "demo", "api.yaml", document({"description": "indivisible literal " * 500}), "abc"
        )
    text = yaml.safe_load((FIXTURES / "oversized.yaml").read_text())
    text["paths"]["/records"]["get"]["operationId"] = "large signature " * 500
    with pytest.raises(OversizeUnitError, match="subtree or repeated context"):
        parser.parse("demo", "api.yaml", yaml.safe_dump(text), "abc")


def test_checked_in_golden_output():
    chunks, _ = OpenAPIChunker().parse(
        "demo", "api.yaml", (FIXTURES / "api.yaml").read_text(), "abc"
    )
    assert chunks == [
        Chunk.model_validate(json.loads(line))
        for line in (FIXTURES / "chunks.jsonl").read_text().splitlines()
    ]

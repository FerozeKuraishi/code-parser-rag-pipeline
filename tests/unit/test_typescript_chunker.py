from pathlib import Path

import pytest

from kb.config import Chunking
from kb.parse.java import OversizeUnitError
from kb.parse.typescript import TypeScriptChunker
from kb.tokens import token_count

FIXTURES = Path(__file__).parents[1] / "fixtures/typescript"


def parse(text, **kwargs):
    return TypeScriptChunker(**kwargs).parse("demo", "src/owner.service.ts", text, "sha")


def test_http_edges_whole_methods_and_outline_body_independence():
    text = (FIXTURES / "owner.service.ts").read_text()
    chunks, edges = parse(text)
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    method = next(chunk for chunk in chunks if chunk.nkey.endswith(".getOwner"))
    assert "this.http.get" in method.content and method.content.strip().endswith("}")
    outline = next(chunk for chunk in chunks if chunk.artifact_kind == "class_outline")
    assert method.parent_id == outline.chunk_id
    assert "return this.http" not in outline.content
    assert {(edge.src_key, edge.rel, edge.dst_key) for edge in edges} == {
        (method.nkey, "calls_api", "api:GET /api/owners/{ownerId}")
    }
    changed, _ = parse(text.replace("return this.http", "const note = 'changed'; return this.http"))
    assert (
        next(c for c in changed if c.chunk_id == outline.chunk_id).content_hash
        == outline.content_hash
    )


def test_aliases_inject_and_unknown_receivers_are_conservative():
    text = """import { HttpClient as Client } from '@angular/common/http';
import { inject as getService } from '@angular/core';
class A {
  private api = getService(Client);
  f(id:number) { this.api.get(`/api/owners/${id}`); this.unknown.get('/untrusted'); }
  g() { this.api.get(`/api/${compute()}`); }
}
"""
    _, edges = parse(text)
    assert [e.dst_key for e in edges] == ["api:GET /api/owners/{id}"]
    _, no_edges = parse("class A { http:any; f(){ this.http.get('/untrusted'); } }")
    assert no_edges == []


def test_static_field_urls_concatenations_and_constructor_assignment():
    text = """import { HttpClient } from '@angular/common/http';
class Owners {
  private origin = 'https://localhost:9966';
  private path = this.origin + '/api/owners';
  private visits:string;
  constructor(private http:HttpClient) { this.visits='/api/visits'; }
  get(id:number) { return this.http.get(this.path + '/' + id + '?expand=pets'); }
  visit(id:number) { return this.http.get(`${this.visits}/${id}`); }
}
"""
    _, edges = parse(text)
    assert {(edge.src_key.rsplit(".", 1)[-1], edge.dst_key) for edge in edges} == {
        ("get", "api:GET /api/owners/{id}"),
        ("visit", "api:GET /api/visits/{id}"),
    }


def test_mutated_cyclic_dynamic_and_unresolved_field_urls_emit_no_guesses():
    text = """import { HttpClient } from '@angular/common/http';
class Owners {
  private changed = '/api/owners';
  private cyclic = this.other;
  private other = this.cyclic;
  private remote = environment.apiUrl;
  private conditional:string;
  constructor(private http:HttpClient) {
    if (production) { this.conditional='/api/prod'; }
  }
  setPath(value:string) { this.changed=value; }
  get(id:number) {
    this.http.get(this.changed + '/' + id);
    this.http.get(this.cyclic);
    this.http.get(this.remote + '/owners/' + id);
    this.http.get(this.conditional);
    this.http.get('/api/' + compute());
  }
}
"""
    assert parse(text)[1] == []


def test_static_fields_and_methods_do_not_borrow_instance_http_bindings():
    text = """import { HttpClient } from '@angular/common/http';
class Owners {
  private path='/api/owners';
  static path='/not-the-instance-path';
  static http:any;
  constructor(private http:HttpClient) {}
  get(id:number) { return this.http.get(this.path + '/' + id); }
  static unknown() { return this.http.get('/untrusted-static-receiver'); }
}
"""
    _, edges = parse(text)
    assert [edge.dst_key for edge in edges] == ["api:GET /api/owners/{id}"]


def test_templates_have_real_html_citation_and_affect_only_component_hash():
    component = (FIXTURES / "owners.component.ts").read_text()
    template = (FIXTURES / "owners.component.html").read_text()
    chunker = TypeScriptChunker(related_files={"src/owners.component.html": template})
    chunks, edges = chunker.parse("demo", "src/owners.component.ts", component, "sha")
    outline = next(c for c in chunks if c.artifact_kind == "class_outline")
    assert "Refresh owners" in outline.embed_text
    assert "Refresh owners" not in outline.content
    assert outline.start_line == 3  # Includes @Component, not just the class declaration.
    assert any(e.dst_key == "ts:src/owners.component.html#template" for e in edges)
    html, _ = chunker.parse("demo", "src/owners.component.html", template, "sha")
    assert html[0].content == template.strip() and html[0].path.endswith(".html")
    changed, _ = TypeScriptChunker(
        related_files={
            "src/owners.component.html": template.replace("Refresh owners", "Refresh pets")
        }
    ).parse("demo", "src/owners.component.ts", component, "sha")
    assert changed[0].content_hash != outline.content_hash
    unsafe = component.replace("./owners.component.html", "../../outside.html")
    _, unsafe_edges = chunker.parse("demo", "src/owners.component.ts", unsafe, "sha")
    assert unsafe_edges == []


def test_template_dependencies_include_missing_safe_refs_and_reset_each_parse():
    component = (FIXTURES / "owners.component.ts").read_text()
    chunker = TypeScriptChunker()
    assert chunker.dependencies == set()
    _, edges = chunker.parse("demo", "src/owners.component.ts", component, "sha")
    assert chunker.dependencies == {"src/owners.component.html"}
    assert not any(edge.rel == "has_template" for edge in edges)
    template = (FIXTURES / "owners.component.html").read_text()
    chunker.related_files["src/owners.component.html"] = template
    chunker.parse("demo", "src/owners.component.ts", component, "sha")
    assert chunker.dependencies == {"src/owners.component.html"}
    chunker.parse("demo", "target/owners.component.ts", component, "sha")
    assert chunker.dependencies == set()
    for invalid in ("../../outside.html", "https://example.invalid/view.html", "bad\\u0000.html"):
        chunker.parse(
            "demo",
            "src/owners.component.ts",
            component.replace("./owners.component.html", invalid),
            "sha",
        )
        assert chunker.dependencies == set()
    chunker.parse(
        "demo", "src/owners.component.ts", component.replace("@Component(", "@Other("), "sha"
    )
    assert chunker.dependencies == set()


def test_tsx_and_repeated_accessor_parts_have_distinct_ids():
    text = """export class View {
  get label() { return 'Owners'; }
  set label(value:string) { this.save(value); }
  render() { return <section>Owner list</section>; }
}
"""
    chunks, _ = TypeScriptChunker().parse("demo", "src/view.tsx", text, "sha")
    accessors = [chunk for chunk in chunks if chunk.nkey.endswith(".label")]
    assert len(accessors) == len({chunk.chunk_id for chunk in accessors}) == 2
    assert [chunk.part for chunk in accessors] == [1, 2]
    assert any("<section>Owner list" in chunk.content for chunk in chunks)


def test_nested_dynamic_this_and_unbound_constructor_do_not_emit_http_edges():
    text = """import { HttpClient } from '@angular/common/http';
class A {
  constructor(http:HttpClient) {}
  f() { this.http.get('/unbound'); }
}
class B {
  constructor(private http:HttpClient) {}
  f() { function other() { this.http.get('/dynamic-this'); } }
}
"""
    _, edges = parse(text)
    assert edges == []


def test_unicode_lines_literal_whitespace_and_formatting_stability():
    text = 'export class A { label="café  owners"; f(x:number) { return x + 1; } }'
    first, _ = parse(text)
    second, _ = parse("\n\n" + text.replace("return x + 1", "return   x+1"))
    assert [(c.chunk_id, c.content_hash) for c in first] == [
        (c.chunk_id, c.content_hash) for c in second
    ]
    assert all(c.start_line == a.start_line + 2 for a, c in zip(first, second, strict=True))
    literal, _ = parse(text.replace("café  owners", "café owners"))
    assert first[0].content_hash != literal[0].content_hash


def test_large_method_splits_between_complete_statements():
    statements = [f'values.push("item-{i}");' for i in range(40)]
    text = (
        "class A { f() { const values:string[]=[];\n"
        + "\n".join(statements)
        + "\nreturn values; } }"
    )
    chunks, _ = parse(text, settings=Chunking(target_min=20, target_max=90, hard_max=140))
    methods = [c for c in chunks if c.artifact_kind == "method"]
    assert len(methods) > 1
    assert all(token_count(c.embed_text) <= 140 for c in chunks)
    assert all(sum(statement in c.content for c in methods) == 1 for statement in statements)
    huge = 'class A { f() { return "' + "x " * 1000 + '"; } }'
    with pytest.raises(OversizeUnitError):
        parse(huge, settings=Chunking(target_min=20, target_max=90, hard_max=140))


def test_dtos_functions_routes_and_error_fallback():
    text = """export interface Owner { id:number; }
export type Id = number;
export const routes: Routes = [{path:'owners',component:OwnersComponent}];
export function valid(id:number) { return id > 0; }
"""
    chunks, _ = parse(text)
    assert {
        "ts:src/owner.service.ts#Owner",
        "ts:src/owner.service.ts#Id",
        "ts:src/owner.service.ts#routes",
        "ts:src/owner.service.ts#valid",
    } <= {c.nkey for c in chunks}
    broken, edges = parse("export class { ??? }\n ???\n ???\n")
    assert broken and all(c.artifact_kind == "parse_fallback" for c in broken)
    assert edges == []
    assert TypeScriptChunker().parse("demo", "target/A.ts", text, "sha") == ([], [])


SERVICE = "src/app/pets/pet.service.ts"
ENVIRONMENT = "src/environments/environment.ts"


def parse_service(text=None, environment=None, path=SERVICE):
    text = text if text is not None else (FIXTURES / "pet.service.ts").read_text()
    env = (
        (FIXTURES / "environments/environment.ts").read_text()
        if environment is None
        else environment
    )
    chunker = TypeScriptChunker(related_files={ENVIRONMENT: env} if env else {})
    chunks, edges = chunker.parse("demo", path, text, "sha")
    return chunker, {(e.src_key.rsplit(".", 1)[-1], e.dst_key) for e in edges}


def test_imported_environment_constants_resolve_real_angular_service_urls():
    chunker, edges = parse_service()
    assert edges == {
        ("getPets", "api:GET /petclinic/api/pets"),
        ("getPetById", "api:GET /petclinic/api/pets/{petId}"),
        # Local consts: an unresolvable runtime value is a path variable; a URL const resolves.
        ("addPet", "api:POST /petclinic/api/owners/{ownerId}/pets"),
    }  # searchPets mutates a `let` URL and is never guessed.
    assert chunker.dependencies == {ENVIRONMENT}


def test_missing_environment_is_a_dependency_without_guessing():
    chunker, edges = parse_service(environment="")
    assert edges == set()
    assert chunker.dependencies == {ENVIRONMENT}


def test_aliased_environment_import_resolves():
    text = (FIXTURES / "pet.service.ts").read_text()
    text = text.replace("import {environment}", "import {environment as env}")
    text = text.replace("environment.REST_API_URL", "env.REST_API_URL")
    _, edges = parse_service(text)
    assert ("getPets", "api:GET /petclinic/api/pets") in edges


@pytest.mark.parametrize(
    "environment",
    [
        # Mutable binding, computed value, mutated property and non-exported constants.
        "export let environment = { REST_API_URL: 'http://localhost:9966/petclinic/api/' };",
        "export const environment = { REST_API_URL: base + '/api/' };",
        "export const environment = { REST_API_URL: 'http://localhost/api/' };\n"
        "environment.REST_API_URL = 'http://elsewhere/';",
        "const environment = { REST_API_URL: 'http://localhost:9966/petclinic/api/' };",
        "export const environment = { REST_API_URL: `http://${host}/api/` };",
        "export const environment = { ...defaults, REST_API_URL: 'http://localhost/api/' };",
    ],
)
def test_unsafe_environment_definitions_emit_no_edges(environment):
    _, edges = parse_service(environment=environment)
    assert edges == set()


def test_shadowed_or_escaping_imports_do_not_resolve():
    text = (FIXTURES / "pet.service.ts").read_text()
    shadowed = text.replace(
        "    const ownerId = pet.owner.id;\n",
        "    const ownerId = pet.owner.id;\n    const environment = { REST_API_URL: '/other/' };\n",
    )
    _, edges = parse_service(shadowed)
    assert not any(name == "addPet" for name, _ in edges)
    # A method-local name cannot shadow the module binding used by a class field initializer.
    assert ("getPets", "api:GET /petclinic/api/pets") in edges
    mutated = text + "\nenvironment.REST_API_URL = '/elsewhere/';\n"
    _, edges = parse_service(mutated)
    assert edges == set()
    parameter = text.replace(
        "getPetById(petId: string)", "getPetById(petId: string, environment: any)"
    )
    parameter = parameter.replace(
        "this.entityUrl + '/' + petId", "environment.REST_API_URL + 'pets/' + petId"
    )
    _, edges = parse_service(parameter)
    assert not any(name == "getPetById" for name, _ in edges)
    escaping = text.replace("'../../environments/environment'", "'../../../../environment'")
    chunker, edges = parse_service(escaping)
    assert edges == set() and chunker.dependencies == set()
    package = text.replace("'../../environments/environment'", "'@app/environment'")
    chunker, edges = parse_service(package)
    assert edges == set() and chunker.dependencies == set()


def test_duplicate_local_const_and_nested_scope_consts_are_not_resolved():
    text = (FIXTURES / "pet.service.ts").read_text()
    nested = text.replace(
        "    const ownersUrl = environment.REST_API_URL + `owners/${ownerId}/pets`;\n",
        "    if (pet) { const ownersUrl = environment.REST_API_URL + 'x'; }\n",
    )
    _, edges = parse_service(nested)
    assert not any(name == "addPet" for name, _ in edges)
    # A local derived from something other than an argument is not a path variable.
    computed = text.replace("const ownerId = pet.owner.id;", "const ownerId = lookup();")
    _, edges = parse_service(computed)
    assert not any(name == "addPet" for name, _ in edges)
    duplicate = text.replace(
        "    return this.http.post<Pet>(ownersUrl, pet)",
        "    { const ownersUrl = '/shadow'; }\n    return this.http.post<Pet>(ownersUrl, pet)",
    )
    _, edges = parse_service(duplicate)
    assert not any(name == "addPet" for name, _ in edges)

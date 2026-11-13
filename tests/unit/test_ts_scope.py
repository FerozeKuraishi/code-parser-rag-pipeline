import pytest
from tree_sitter_language_pack import get_parser

from kb.parse import ts_scope


def tree(text):
    data = text.encode()
    return get_parser("typescript").parse(data).root_node, data


def first(root, kind):
    pending = [root]
    while pending:
        node = pending.pop()
        if node.type == kind:
            return node
        pending.extend(reversed(node.named_children))
    raise AssertionError(kind)


@pytest.mark.parametrize(
    ("specifier", "expected"),
    [
        ("../../environments/environment", "src/environments/environment.ts"),
        ("./owner", "src/app/owners/owner.ts"),
        ("./owner.ts", "src/app/owners/owner.ts"),
        ("./owner.js", "src/app/owners/owner.ts"),
        ("../../../../escape", None),
        ("../../..", None),
        ("@app/environment", None),
        ("environment", None),
        ("/abs/environment", None),
        ("./a\\b", None),
        ("./a?x", None),
        ("./a#x", None),
        ("./c:x", None),
        (None, None),
    ],
)
def test_relative_module(specifier, expected):
    assert ts_scope.relative_module("src/app/owners/owner.service.ts", specifier) == expected


def test_module_bindings_named_aliases_and_exclusions():
    root, data = tree(
        "import { environment } from '../../environments/environment';\n"
        "import { A as B, C } from './models';\n"
        "import Default from './default';\n"
        "import * as ns from './ns';\n"
        "import type { T } from './types';\n"
        "import { HttpClient } from '@angular/common/http';\n"
        "import { C } from './other';\n"
    )
    bindings = ts_scope.module_bindings(root, data, "src/app/owners/owner.service.ts")
    assert bindings == {
        "environment": ("src/environments/environment.ts", "environment"),
        "B": ("src/app/owners/models.ts", "A"),
    }


def test_module_bindings_drop_names_mutated_in_the_importing_file():
    root, data = tree(
        "import { environment, other } from './env';\nfunction f() { environment.url = '/x'; }\n"
    )
    assert ts_scope.module_bindings(root, data, "src/a.ts") == {"other": ("src/env.ts", "other")}


def test_mutated_roots_reduce_targets_to_root_identifiers():
    root, data = tree(
        "a.b.c = 1; b[0] += 2; c!.d++; delete d.e; (e).f = 3; g = 4; typeof h.i; this.j = 5;"
    )
    assert ts_scope.mutated_roots(root, data) == {"a", "b", "c", "d", "e", "g"}


def test_module_constants_strings_objects_and_conservative_rejections():
    text = """export const environment = {
  production: false,
  REST_API_URL: 'http://localhost:9966/petclinic/api/',
  'quoted-key': "q",
  computed: base + '/x',
  dup: 'a',
  dup: 'b',
};
export const API = '/api';
export const spread = { ...defaults, url: '/x' };
export const short = { url };
export const computedKey = { [k]: '/x' };
export let mutable = '/let';
const hidden = '/hidden';
export const changed = { url: '/x' };
changed.url = '/y';
export const templated = `/api/${v}`;
"""
    constants = ts_scope.module_constants(text)
    assert constants == {
        "environment": {
            "production": None,
            "REST_API_URL": "http://localhost:9966/petclinic/api/",
            "quoted-key": "q",
            "computed": None,
            "dup": None,
        },
        "API": "/api",
    }
    assert ts_scope.module_constants("export const x = {") == {}


def test_declared_names_cover_params_patterns_and_nested_declarations():
    root, data = tree(
        "function f(a: string, {b, c: d}: any, [e]: any[], g = h, ...rest: any[]) {\n"
        "  const x = 1; let {y} = o; var [z] = arr;\n"
        "  if (a) { const inner = 2; }\n"
        "  function named() {} class K {}\n"
        "  try {} catch (err) {}\n"
        "  for (const item of items) {}\n"
        "  const fn = (p) => { const q = p; };\n"
        "}\n"
    )
    names = ts_scope.declared_names(first(root, "function_declaration"), data)
    assert {
        "a",
        "b",
        "d",
        "e",
        "g",
        "rest",
        "x",
        "y",
        "z",
        "inner",
        "named",
        "K",
        "err",
        "item",
        "fn",
        "p",
        "q",
    } <= names
    assert not {"c", "h", "o", "arr", "items", "string", "any"} & names


def test_top_level_consts_only_once_declared_direct_children():
    root, data = tree(
        "function f() {\n"
        "  const a = '/a';\n"
        "  const b = a + '/b', c = '/c';\n"
        "  let d = '/d';\n"
        "  if (x) { const e = '/e'; }\n"
        "  const e = '/outer';\n"
        "  const {g} = obj;\n"
        "}\n"
    )
    body = first(root, "statement_block")
    consts = ts_scope.top_level_consts(body, data)
    assert set(consts) == {"a", "b", "c"}
    assert data[consts["a"].start_byte : consts["a"].end_byte] == b"'/a'"
    assert ts_scope.top_level_consts(first(root, "identifier"), data) == {}


def test_enclosing_declared_and_root_identifier():
    root, data = tree(
        "class A { constructor(base: string) { const local = 1; this.url = base.x!.y; } }"
    )
    assignment = first(root, "assignment_expression")
    assert {"base", "local"} <= ts_scope.enclosing_declared(assignment, data)
    right = assignment.child_by_field_name("right")
    assert ts_scope.root_identifier(right, data) == "base"
    assert ts_scope.root_identifier(first(root, "number"), data) is None

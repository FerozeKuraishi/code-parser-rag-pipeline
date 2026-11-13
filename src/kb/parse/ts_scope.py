"""Conservative lexical-scope helpers for resolving TypeScript URL constants.

Over-approximating declared names only ever blocks a resolution; it never invents one.
"""

import ast
import posixpath
from collections import Counter

from tree_sitter_language_pack import get_parser

FUNCTION_TYPES = frozenset(
    {
        "method_definition",
        "function_declaration",
        "generator_function_declaration",
        "function_expression",
        "arrow_function",
    }
)
_REDUCIBLE = {"member_expression", "subscript_expression"}
_WRAPPERS = {"non_null_expression", "parenthesized_expression"}


def _text(data, node):
    return data[node.start_byte : node.end_byte].decode("utf-8")


def _string(data, node):
    if node is None or node.type != "string":
        return None
    try:
        value = ast.literal_eval(_text(data, node))
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None
    return value if isinstance(value, str) else None


def _walk(node):
    pending = [node]
    while pending:
        current = pending.pop()
        yield current
        pending.extend(reversed(current.named_children))


def _is_const(declaration):
    kind = declaration.child_by_field_name("kind")
    return declaration.type == "lexical_declaration" and kind is not None and kind.type == "const"


def relative_module(path, specifier):
    """Resolve a relative import to a repo-relative `.ts` path, refusing escapes."""
    if not isinstance(specifier, str) or not specifier.startswith(("./", "../")):
        return None
    if any(character in specifier for character in ("\\", "\0", "?", "#", ":")):
        return None
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(path), specifier))
    if joined in {".", ".."} or joined.startswith(("../", "/")):
        return None
    if joined.endswith(".ts"):
        return joined
    if joined.endswith(".js"):
        return joined[:-3] + ".ts"
    return joined + ".ts"


def root_identifier(node, data):
    """Return the identifier at the root of `a.b[c]!.d`, or None for any other shape."""
    while node is not None:
        if node.type in _REDUCIBLE:
            node = node.child_by_field_name("object")
        elif node.type in _WRAPPERS:
            if len(node.named_children) != 1:
                return None
            node = node.named_children[0]
        elif node.type == "identifier":
            return _text(data, node)
        else:
            return None
    return None


def mutated_roots(root, data):
    """Root identifiers of every assignment, update or delete target in the tree."""
    roots = set()
    for node in _walk(root):
        target = None
        if node.type in {"assignment_expression", "augmented_assignment_expression"}:
            target = node.child_by_field_name("left")
        elif node.type == "update_expression":
            target = node.child_by_field_name("argument")
        elif node.type == "unary_expression":
            operator = node.child_by_field_name("operator")
            if operator is not None and operator.type == "delete":
                target = node.child_by_field_name("argument")
        name = root_identifier(target, data)
        if name is not None:
            roots.add(name)
    return roots


def module_bindings(root, data, path):
    """Map local named-import aliases to (module path, exported name) for relative imports."""
    bindings, conflicts = {}, set()
    for statement in root.named_children:
        if statement.type != "import_statement" or any(
            child.type == "type" for child in statement.children
        ):
            continue
        module = relative_module(path, _string(data, statement.child_by_field_name("source")))
        if module is None:
            continue
        for specifier in _walk(statement):
            if specifier.type != "import_specifier" or any(
                child.type == "type" for child in specifier.children
            ):
                continue
            name = specifier.child_by_field_name("name")
            if name is None:
                continue
            alias = specifier.child_by_field_name("alias")
            exported = _text(data, name)
            local = _text(data, alias) if alias is not None else exported
            target = (module, exported)
            if bindings.get(local, target) != target:
                conflicts.add(local)
            bindings[local] = target
    blocked = conflicts | mutated_roots(root, data)
    return {local: target for local, target in bindings.items() if local not in blocked}


def _object_constant(data, node):
    values, seen = {}, Counter()
    for child in node.named_children:
        if child.type == "comment":
            continue
        if child.type != "pair":
            return None
        key = child.child_by_field_name("key")
        if key is None:
            return None
        if key.type == "property_identifier":
            name = _text(data, key)
        elif key.type == "string":
            name = _string(data, key)
            if name is None:
                return None
        else:
            return None
        seen[name] += 1
        values[name] = _string(data, child.child_by_field_name("value"))
    return {name: (value if seen[name] == 1 else None) for name, value in values.items()}


def module_constants(text):
    """Exported top-level `const` strings and flat string-valued object literals."""
    data = text.encode("utf-8")
    root = get_parser("typescript").parse(data).root_node
    if root.has_error:
        return {}
    constants, counts = {}, Counter()
    for statement in root.named_children:
        if statement.type != "export_statement":
            continue
        declaration = statement.child_by_field_name("declaration")
        if declaration is None or not _is_const(declaration):
            continue
        for declarator in declaration.named_children:
            if declarator.type != "variable_declarator":
                continue
            name, value = (
                declarator.child_by_field_name("name"),
                declarator.child_by_field_name("value"),
            )
            if name is None or name.type != "identifier" or value is None:
                continue
            key = _text(data, name)
            counts[key] += 1
            if value.type == "string":
                resolved = _string(data, value)
            elif value.type == "object":
                resolved = _object_constant(data, value)
            else:
                resolved = None
            if resolved is not None:
                constants[key] = resolved
    blocked = mutated_roots(root, data) | {key for key, count in counts.items() if count > 1}
    return {key: value for key, value in constants.items() if key not in blocked}


def _pattern_names(data, node):
    names, pending = [], [node]
    while pending:
        current = pending.pop()
        if current is None:
            continue
        if current.type in {"identifier", "shorthand_property_identifier_pattern"}:
            names.append(_text(data, current))
        elif current.type == "pair_pattern":
            pending.append(current.child_by_field_name("value"))
        elif current.type in {"assignment_pattern", "object_assignment_pattern"}:
            pending.append(current.child_by_field_name("left"))
        elif current.type in {"object_pattern", "array_pattern", "rest_pattern"}:
            pending.extend(reversed(current.named_children))
    return names


def _parameter_names(data, function):
    single = function.child_by_field_name("parameter")
    if single is not None:
        return _pattern_names(data, single)
    parameters = function.child_by_field_name("parameters")
    names = []
    for parameter in parameters.named_children if parameters is not None else []:
        if parameter.type in {"required_parameter", "optional_parameter"}:
            names.extend(_pattern_names(data, parameter.child_by_field_name("pattern")))
    return names


def _declarations(data, subtree):
    """Every declaration occurrence inside a subtree, nested functions included."""
    names = []
    for node in _walk(subtree):
        if node.type == "variable_declarator":
            names.extend(_pattern_names(data, node.child_by_field_name("name")))
        elif node.type in {
            "function_declaration",
            "generator_function_declaration",
            "class_declaration",
        }:
            name = node.child_by_field_name("name")
            if name is not None:
                names.append(_text(data, name))
        elif node.type == "catch_clause":
            names.extend(_pattern_names(data, node.child_by_field_name("parameter")))
        elif node.type == "for_in_statement":
            names.extend(_pattern_names(data, node.child_by_field_name("left")))
        if node is not subtree and node.type in FUNCTION_TYPES:
            names.extend(_parameter_names(data, node))
    return names


def declared_names(function_node, data):
    """Over-approximate every name bound by a function's parameters or body."""
    names = set(_parameter_names(data, function_node))
    body = function_node.child_by_field_name("body")
    if body is not None:
        names.update(_declarations(data, body))
    return names


def top_level_consts(body, data):
    """Direct `const name = value` statements whose name is declared exactly once in body."""
    if body is None or body.type != "statement_block":
        return {}
    consts = {}
    for statement in body.named_children:
        if not _is_const(statement):
            continue
        for declarator in statement.named_children:
            name, value = (
                declarator.child_by_field_name("name"),
                declarator.child_by_field_name("value"),
            )
            if (
                declarator.type == "variable_declarator"
                and name is not None
                and name.type == "identifier"
                and value is not None
            ):
                consts[_text(data, name)] = value
    counts = Counter(_declarations(data, body))
    return {name: value for name, value in consts.items() if counts[name] == 1}


def enclosing_declared(node, data):
    """Names bound by every function enclosing node (parameters and body declarations)."""
    names = set()
    ancestor = node.parent if node is not None else None
    while ancestor is not None:
        if ancestor.type in FUNCTION_TYPES:
            names.update(declared_names(ancestor, data))
        ancestor = ancestor.parent
    return names

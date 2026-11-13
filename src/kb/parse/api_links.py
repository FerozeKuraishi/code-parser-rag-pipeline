"""Conservative bridges from generated Java API contracts to indexed operations."""

import json
import re
from collections import defaultdict
from urllib.parse import unquote, urlsplit

from tree_sitter_language_pack import get_parser

from kb.models import Edge
from kb.parse.java import CLASSES
from kb.parse.java_links import arity, walk
from kb.parse.openapi import METHODS, _load_yaml

SPRING = "org.springframework.web.bind.annotation."
MAPPINGS = {
    "RequestMapping",
    "GetMapping",
    "PostMapping",
    "PutMapping",
    "PatchMapping",
    "DeleteMapping",
}


def _interface(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", tag):
        return None
    return "".join(word[0].upper() + word[1:] for word in re.split("[-_]", tag)) + "Api"


def _server_path(server, route):
    if not isinstance(server, dict) or not isinstance(server.get("url"), str):
        return None
    url = server["url"]
    if re.search(r"[{}$\\\s]", unquote(url)):
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.query or parsed.fragment or parsed.username or parsed.password:
        return None
    if parsed.scheme:
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
    elif parsed.netloc or not parsed.path.startswith("/"):
        return None
    return parsed.path.rstrip("/") + "/" + route.lstrip("/")


def _contracts(documents, indexed):
    records, aliases = [], []
    for path in sorted(indexed):
        if path not in documents:
            continue
        try:
            raw = _load_yaml(documents[path])
        except ValueError:
            continue
        if not isinstance(raw, dict) or not isinstance(raw.get("paths"), dict):
            continue
        for route, item in raw["paths"].items():
            if (
                not isinstance(route, str)
                or not route.startswith("/")
                or not isinstance(item, dict)
                or "$ref" in item
            ):
                continue
            for method, operation in item.items():
                if (
                    not isinstance(method, str)
                    or method.lower() not in METHODS
                    or not isinstance(operation, dict)
                    or "$ref" in operation
                ):
                    continue
                key = f"api:{method.upper()} {route}"
                if key not in indexed[path]:
                    continue
                operation_id = operation.get("operationId")
                tags = operation.get("tags", [])
                tags = tags if isinstance(tags, list) else []
                interfaces = {name for tag in tags if (name := _interface(tag))}
                records.append((path, key, operation_id, interfaces))
                servers = operation.get("servers", item.get("servers", raw.get("servers", [])))
                for server in servers if isinstance(servers, list) else []:
                    alias = _server_path(server, route)
                    if alias is not None and alias != route:
                        aliases.append((f"api:{method.upper()} {alias}", key, path))
    return records, aliases


def _java_classes(text, indexed_classes):
    data = text.encode("utf-8")
    root = get_parser("java").parse(data).root_node
    if root.has_error:
        return

    def source(node):
        return data[node.start_byte : node.end_byte].decode("utf-8") if node is not None else ""

    package, imports, stars = "", {}, set()
    for node in root.named_children:
        if node.type == "package_declaration":
            package = source(node).removeprefix("package").strip().rstrip(";").strip()
        elif node.type == "import_declaration" and not source(node).startswith("import static"):
            value = source(node).removeprefix("import").strip().rstrip(";").strip()
            if value.endswith(".*"):
                stars.add(value[:-2])
            else:
                name = value.rsplit(".", 1)[-1]
                imports[name] = value if name not in imports or imports[name] == value else None

    local_names = {
        source(node.child_by_field_name("name")) for node in walk(root) if node.type in CLASSES
    }

    def annotation_name(node):
        value = source(node.child_by_field_name("name"))
        if "." in value:
            return value
        if value in local_names:
            return None
        if value in imports:
            return imports[value]
        if value == "Override":
            return "java.lang.Override"
        if stars == {SPRING.rstrip(".")}:
            return SPRING + value
        return None

    def annotations(node):
        modifiers = next(
            (child for child in node.named_children if child.type == "modifiers"), None
        )
        return (
            [
                child
                for child in modifiers.named_children
                if child.type in {"annotation", "marker_annotation"}
            ]
            if modifiers
            else []
        )

    def static_mapping(annotation):
        arguments = annotation.child_by_field_name("arguments")
        for arg in arguments.named_children if arguments else []:
            value = arg
            if arg.type == "element_value_pair":
                if source(arg.child_by_field_name("key")) not in {"value", "path"}:
                    continue
                value = arg.child_by_field_name("value")
            values = (
                value.named_children if value.type == "element_value_array_initializer" else [value]
            )
            for item in values:
                if item.type != "string_literal":
                    return False
                try:
                    literal = json.loads(source(item))
                except ValueError:
                    return False
                if "${" in literal or "#{" in literal:
                    return False
        return True

    for node in walk(root):
        if node.type != "class_declaration":
            continue
        names, ancestor = [], node
        while ancestor is not None:
            if ancestor.type in CLASSES:
                names.append(source(ancestor.child_by_field_name("name")))
            ancestor = ancestor.parent
        owner = ".".join(filter(None, [package, *reversed(names)]))
        if owner not in indexed_classes:
            continue
        marks = annotations(node)
        if not any(annotation_name(mark) == SPRING + "RestController" for mark in marks):
            continue
        if any(
            annotation_name(mark) == SPRING + "RequestMapping" and not static_mapping(mark)
            for mark in marks
        ):
            continue
        interfaces = node.child_by_field_name("interfaces")
        if interfaces is None:
            continue
        declared = next(
            (child for child in interfaces.named_children if child.type == "type_list"), None
        )
        implemented = set()
        for interface in declared.named_children if declared else []:
            value = source(interface)
            if interface.type == "generic_type":
                continue
            resolved = (
                value if "." in value else imports.get(value) if value not in local_names else None
            )
            if resolved and ".api." in resolved:
                implemented.add(resolved.rsplit(".", 1)[-1])
        if not implemented:
            continue
        methods = []
        body = node.child_by_field_name("body")
        for method in body.named_children if body else []:
            if method.type != "method_declaration":
                continue
            marks = annotations(method)
            if not any(annotation_name(mark) == "java.lang.Override" for mark in marks):
                continue
            if any(annotation_name(mark) in {SPRING + name for name in MAPPINGS} for mark in marks):
                continue
            parameters = method.child_by_field_name("parameters")
            count = (
                len(
                    [
                        child
                        for child in parameters.named_children
                        if child.type
                        in {"formal_parameter", "spread_parameter", "receiver_parameter"}
                    ]
                )
                if parameters
                else 0
            )
            methods.append((source(method.child_by_field_name("name")), count))
        yield owner, implemented, methods


def extract_api_links(repo, documents, chunks, changed_paths):
    """Read same-repo staged metadata; emit only edges owned by changed paths."""
    indexed, classes, members = defaultdict(set), defaultdict(set), defaultdict(set)
    for chunk in chunks:
        if chunk.repo != repo or chunk.layer != 1:
            continue
        if chunk.artifact_kind == "operation" and chunk.nkey.startswith("api:"):
            indexed[chunk.path].add(chunk.nkey)
        elif chunk.artifact_kind == "class_outline" and chunk.nkey.startswith("java:"):
            classes[chunk.path].add(chunk.nkey.removeprefix("java:"))
        match = re.fullmatch(r"java:(.+)#([^#(]+)\((.*)\)", chunk.nkey)
        if match:
            members[chunk.path, match[1], match[2], arity(match[3])].add(chunk.nkey)
    records, aliases = _contracts(documents, indexed)
    by_id, by_interface = defaultdict(set), defaultdict(list)
    for path, key, operation_id, interfaces in records:
        if isinstance(operation_id, str):
            by_id[operation_id].add((path, key))
        for interface in interfaces:
            by_interface[interface].append((path, key, operation_id))
    dependencies, edges = {}, {}

    def emit(source, relation, target, path):
        if path in changed_paths:
            edge = Edge(src_key=source, rel=relation, dst_key=target, repo=repo, path=path)
            edges[source, relation, target, path] = edge

    targets = defaultdict(set)
    for alias, key, _ in aliases:
        targets[alias].add(key)
    for alias, key, path in aliases:
        if len(targets[alias]) == 1 and (
            alias not in {key for keys in indexed.values() for key in keys}
        ):
            emit(alias, "route_alias", key, path)
    for path in sorted(classes):
        if path not in documents:
            continue
        for owner, interfaces, methods in _java_classes(documents[path], classes[path]):
            candidates = {item for interface in interfaces for item in by_interface[interface]}
            if candidates:
                dependencies.setdefault(path, set()).update(item[0] for item in candidates)
            for name, count in methods:
                matches = {
                    (contract, key)
                    for contract, key, operation_id in candidates
                    if operation_id == name and len(by_id[operation_id]) == 1
                }
                method_keys = members[path, owner, name, count]
                if len(matches) == 1 and len(method_keys) == 1:
                    emit(next(iter(method_keys)), "exposes", next(iter(matches))[1], path)
    return [edges[key] for key in sorted(edges)], dependencies

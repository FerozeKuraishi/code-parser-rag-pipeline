"""Conservative name-based Java dependencies from AST nodes and staged symbols."""

import json
import re
from collections import defaultdict

from tree_sitter_language_pack import get_parser

from kb.models import Edge
from kb.parse.java import CLASSES, METHODS

HTTP = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "PatchMapping": "PATCH",
    "DeleteMapping": "DELETE",
}
FRAMEWORK = {
    name: {"org.springframework.web.bind.annotation." + name}
    for name in (*HTTP, "RequestMapping", "RequestMethod")
}
FRAMEWORK.update(
    {
        "Table": {"jakarta.persistence.Table", "javax.persistence.Table"},
        "KafkaListener": {"org.springframework.kafka.annotation.KafkaListener"},
        "KafkaTemplate": {"org.springframework.kafka.core.KafkaTemplate"},
        "Value": {"org.springframework.beans.factory.annotation.Value"},
        "ConfigurationProperties": {
            "org.springframework.boot.context.properties.ConfigurationProperties"
        },
    }
)


def walk(node):
    stack = [node]
    while stack:
        item = stack.pop()
        yield item
        stack.extend(reversed(item.named_children))


def walk_callable(node):
    """Do not attribute nested classes, methods or lambdas to their outer caller."""
    stack = [node]
    while stack:
        item = stack.pop()
        if item is not node and item.type in CLASSES | METHODS | {
            "class_body",
            "lambda_expression",
        }:
            continue
        yield item
        stack.extend(reversed(item.named_children))


def arity(parameters):
    if not parameters:
        return 0
    depth, count = 0, 1
    for char in parameters:
        if char in "<([":
            depth += 1
        elif char in ">)]":
            depth -= 1
        elif char == "," and depth == 0:
            count += 1
    return count


def extract_edges(repo, path, text, chunks):
    data = text.encode()
    root = get_parser("java").parse(data).root_node
    if root.has_error:
        return []

    def source(node):
        return data[node.start_byte : node.end_byte].decode() if node is not None else ""

    classes = {
        c.nkey.removeprefix("java:")
        for c in chunks
        if c.layer == 1 and c.artifact_kind == "class_outline" and c.nkey.startswith("java:")
    }
    methods = defaultdict(set)
    for chunk in chunks:
        match = re.fullmatch(r"java:(.+)#([^#(]+)\((.*)\)", chunk.nkey)
        if chunk.layer == 1 and match:
            methods[match[1], match[2], arity(match[3])].add(chunk.nkey)
    package, imports, stars = "", {}, []
    for node in root.named_children:
        if node.type == "package_declaration":
            package = source(node).removeprefix("package").strip().rstrip(";").strip()
        elif node.type == "import_declaration" and not source(node).startswith("import static"):
            value = source(node).removeprefix("import").strip().rstrip(";").strip()
            if value.endswith(".*"):
                stars.append(value[:-2])
            else:
                name = value.rsplit(".", 1)[-1]
                imports[name] = value if name not in imports or imports[name] == value else None

    def erased_type(value):
        depth, result = 0, []
        for char in value:
            if char == "<":
                depth += 1
            elif char == ">":
                depth = max(0, depth - 1)
            elif depth == 0:
                result.append(char)
        return "".join(result).replace("[]", "").replace("...", "").strip()

    def lexical_type(value, owner):
        scope = owner
        while scope and scope != package:
            if scope.rsplit(".", 1)[-1] == value:
                return scope
            candidate = scope + "." + value
            if candidate in classes:
                return candidate
            scope = scope.rsplit(".", 1)[0] if "." in scope else ""
        return None

    def resolve_type(value, owner=""):
        value = erased_type(value)
        if "." in value and value in classes:
            return value
        lexical = lexical_type(value, owner)
        if lexical:
            return lexical
        head, _, tail = value.partition(".")
        if head in imports:
            imported = imports[head]
            candidate = imported + ("." + tail if tail else "") if imported else None
            return candidate if candidate in classes else None
        same_package = ".".join(part for part in (package, value) if part)
        if same_package in classes:
            return same_package
        found = {prefix + "." + value for prefix in stars} & classes
        return next(iter(found)) if len(found) == 1 else None

    def framework_type(value, owner=""):
        value = erased_type(value)
        name = value.rsplit(".", 1)[-1]
        allowed = FRAMEWORK.get(name, set())
        if not allowed:
            return None
        if "." in value:
            return name if value in allowed else None
        lexical = lexical_type(value, owner)
        if lexical:
            return name if lexical in allowed else None
        if value in imports:
            return name if imports[value] in allowed else None
        same_package = ".".join(part for part in (package, value) if part)
        if same_package in classes:
            return name if same_package in allowed else None
        candidates = {prefix + "." + value for prefix in stars}
        known = candidates & classes
        framework = candidates & allowed
        return name if len(framework) == 1 and not (known - framework) else None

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

    def literal(node):
        if node is None or node.type != "string_literal":
            return None
        try:
            return json.loads(source(node))
        except ValueError:
            return None

    def annotation_values(node, owner=""):
        result = defaultdict(list)
        arguments = next(
            (child for child in node.named_children if child.type == "annotation_argument_list"),
            None,
        )
        for child in arguments.named_children if arguments else []:
            name, value = "value", child
            if child.type == "element_value_pair":
                name = source(child.child_by_field_name("key"))
                value = child.child_by_field_name("value")
            if value is not None:
                result[name]  # Keep unresolved-but-present attributes distinct from defaults.
                items = (
                    value.named_children
                    if value.type == "element_value_array_initializer"
                    else [value]
                )
                for item in items:
                    resolved = constant_string(item)
                    if resolved is not None:
                        result[name].append(resolved)
                    elif name == "method" and item.type == "field_access":
                        obj = source(item.child_by_field_name("object"))
                        field = source(item.child_by_field_name("field"))
                        if framework_type(obj, owner) == "RequestMethod" and field in {
                            "GET",
                            "POST",
                            "PUT",
                            "PATCH",
                            "DELETE",
                            "HEAD",
                            "OPTIONS",
                            "TRACE",
                        }:
                            result[name].append(field)
        return result

    def constant_string(node, depth=0):
        if node is None or depth > 16:
            return None
        value = literal(node)
        if value is not None:
            return value
        if node.type == "parenthesized_expression" and len(node.named_children) == 1:
            return constant_string(node.named_children[0], depth + 1)
        if node.type == "binary_expression" and source(node.child_by_field_name("operator")) == "+":
            left = constant_string(node.child_by_field_name("left"), depth + 1)
            right = constant_string(node.child_by_field_name("right"), depth + 1)
            return left + right if left is not None and right is not None else None
        return None

    def ann_name(node, owner):
        return framework_type(source(node.child_by_field_name("name")), owner)

    def mapping_paths(values):
        routes = (
            values["path"] if "path" in values else values["value"] if "value" in values else [""]
        )
        return [route for route in routes if "${" not in route and "#{" not in route]

    def table_identifier(value):
        if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
            return value[1:-1].replace('""', '"')
        return value.upper()

    found = {}

    def add(src, rel, dst):
        if src != dst:
            found[src, rel, dst] = Edge(src_key=src, rel=rel, dst_key=dst, repo=repo, path=path)

    def configures(property_name, target):
        prefix = property_name.split(".", 1)[0]
        for key in {
            chunk.nkey
            for chunk in chunks
            if chunk.repo == repo
            and chunk.layer == 1
            and chunk.source_type == "config"
            and chunk.nkey.endswith(":" + prefix)
        }:
            add(key, "configures", target)

    def value_configures(annotation, target):
        for value in annotation_values(annotation).get("value", []):
            match = re.fullmatch(r"\$\{([^}:]+)(?::[^}]*)?\}", value)
            if match:
                configures(match[1], target)

    by_id = {c.chunk_id: c for c in chunks}
    for chunk in chunks:
        if (
            chunk.repo == repo
            and chunk.path == path
            and chunk.layer == 1
            and chunk.parent_id in by_id
        ):
            add(by_id[chunk.parent_id].nkey, "contains", chunk.nkey)

    def type_dependencies(node, src, owner):
        pending = [node]
        while pending:
            child = pending.pop()
            if child.type in {"type_identifier", "scoped_type_identifier"}:
                resolved = resolve_type(source(child), owner)
                if resolved:
                    add(src, "uses_type", "java:" + resolved)
            else:
                pending.extend(reversed(child.named_children))

    def method_key(node, owner):
        name = source(node.child_by_field_name("name")) or owner.rsplit(".", 1)[-1]
        parameters = node.child_by_field_name("parameters")
        types = []
        for parameter in parameters.named_children if parameters else []:
            if parameter.type == "receiver_parameter":
                continue
            typed = parameter.child_by_field_name("type")
            if typed is None:
                typed = next(
                    (
                        child
                        for child in parameter.named_children
                        if child.type not in {"modifiers", "variable_declarator", "identifier"}
                    ),
                    None,
                )
            value = re.sub(r"\s+", "", source(typed))
            if parameter.type == "spread_parameter":
                value += "..."
            value += re.sub(r"\s+", "", source(parameter.child_by_field_name("dimensions")))
            types.append(value)
        return f"java:{owner}#{name}({','.join(types)})"

    def bindings(nodes, owner):
        result = {}
        for member in nodes:
            if member.type == "field_declaration":
                typed = member.child_by_field_name("type")
                target = resolve_type(source(typed), owner)
                for declaration in member.named_children:
                    if declaration.type == "variable_declarator":
                        result[source(declaration.child_by_field_name("name"))] = (
                            target,
                            source(typed),
                        )
        return result

    def visit_class(node, namespace):
        owner = ".".join(
            part for part in (namespace, source(node.child_by_field_name("name"))) if part
        )
        class_key = "java:" + owner
        body = node.child_by_field_name("body")
        if body is None:
            return
        members = [
            child
            for member in body.named_children
            for child in (
                member.named_children if member.type == "enum_body_declarations" else [member]
            )
        ]
        fields = bindings(members, owner)
        base_paths = [""]
        for annotation in annotations(node):
            name, values = ann_name(annotation, owner), annotation_values(annotation, owner)
            if name == "Table":
                table = (values.get("name") or values.get("value") or [None])[0]
                schema = (values["schema"] or [None])[0] if "schema" in values else "PUBLIC"
                if table and schema is not None:
                    add(
                        class_key,
                        "reads",
                        "table:"
                        + table_identifier(schema or "PUBLIC")
                        + "."
                        + table_identifier(table),
                    )
            elif name == "RequestMapping":
                base_paths = mapping_paths(values)
            elif name == "ConfigurationProperties":
                for prefix in values.get("prefix", values.get("value", [])):
                    configures(prefix, class_key)
        for member in members:
            if member.type not in METHODS | CLASSES:
                type_dependencies(member, class_key, owner)
                if member.type == "field_declaration":
                    for annotation in annotations(member):
                        if ann_name(annotation, owner) == "Value":
                            value_configures(annotation, class_key)
        for child in node.named_children:
            if child.type in {"super_interfaces", "superclass", "extends_interfaces"}:
                type_dependencies(child, class_key, owner)
                pending = [child]
                while pending:
                    target = pending.pop()
                    if target.type in {"generic_type", "scoped_type_identifier", "type_identifier"}:
                        resolved = resolve_type(source(target), owner)
                        if resolved:
                            add(class_key, "implements", "java:" + resolved)
                    elif target.type != "type_arguments":
                        pending.extend(reversed(target.named_children))
        for member in members:
            if member.type in CLASSES:
                visit_class(member, owner)
                continue
            if member.type not in METHODS:
                continue
            key = method_key(member, owner)
            if key not in {c.nkey for c in chunks if c.repo == repo and c.path == path}:
                continue
            add(class_key, "contains", key)
            member_body = member.child_by_field_name("body")
            for child in member.named_children:
                if child != member_body:
                    type_dependencies(child, key, owner)
            for annotation in annotations(member):
                name, values = ann_name(annotation, owner), annotation_values(annotation, owner)
                if name in HTTP or name == "RequestMapping":
                    routes = mapping_paths(values)
                    verbs = [HTTP[name]] if name in HTTP else values.get("method", [])
                    for base in base_paths:
                        for route in routes:
                            full = "/" + "/".join(
                                segment
                                for segment in (base.strip("/"), route.strip("/"))
                                if segment
                            )
                            for verb in verbs:
                                add(key, "exposes", f"api:{verb} {full}")
                elif name == "KafkaListener":
                    for topic in values.get("topics", []):
                        if "${" not in topic and "#{" not in topic:
                            add(key, "consumes", "topic:" + topic)
                elif name == "Value":
                    value_configures(annotation, key)
            if member_body is None:
                continue
            scope = dict(fields)
            parameters = member.child_by_field_name("parameters")
            for parameter in parameters.named_children if parameters else []:
                name = source(parameter.child_by_field_name("name"))
                typed = source(parameter.child_by_field_name("type"))
                if name:
                    scope[name] = resolve_type(typed, owner), typed
            for declaration in walk_callable(member_body):
                if declaration.type == "local_variable_declaration":
                    typed = source(declaration.child_by_field_name("type"))
                    for variable in declaration.named_children:
                        if variable.type == "variable_declarator":
                            name = source(variable.child_by_field_name("name"))
                            target = (resolve_type(typed, owner), typed)
                            scope[name] = (
                                target if name not in scope or scope[name] == target else (None, "")
                            )
            for call in walk_callable(member_body):
                if call.type != "method_invocation":
                    continue
                receiver = source(call.child_by_field_name("object"))
                name = source(call.child_by_field_name("name"))
                arguments = call.child_by_field_name("arguments")
                count = len(arguments.named_children) if arguments else 0
                binding_scope = fields if receiver.startswith("this.") else scope
                binding_name = receiver.removeprefix("this.")
                binding = binding_scope.get(binding_name, (None, ""))
                if not receiver or receiver == "this":
                    target = owner
                elif binding_name in binding_scope:
                    target = binding[0]
                else:
                    target = resolve_type(receiver, owner)
                options = methods.get((target, name, count), set())
                if len(options) == 1:
                    add(key, "calls", next(iter(options)))
                elif target:
                    add(key, "uses_type", "java:" + target)
                if (
                    name == "send"
                    and framework_type(binding[1], owner) == "KafkaTemplate"
                    and arguments
                    and arguments.named_children
                ):
                    topic = literal(arguments.named_children[0])
                    if topic and "${" not in topic:
                        add(key, "produces", "topic:" + topic)

    for node in root.named_children:
        if node.type in CLASSES:
            visit_class(node, package)
    return list(found.values())

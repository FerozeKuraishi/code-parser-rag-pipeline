"""Tree-sitter TypeScript units; local-worker draft repaired against AST fixtures."""

import ast
import logging
import posixpath
from collections import Counter
from dataclasses import dataclass
from urllib.parse import urlsplit

from tree_sitter_language_pack import get_parser

from kb.models import Edge
from kb.parse import ts_scope
from kb.parse.common import ChunkBuilder, canonical_source, excluded
from kb.parse.java import OversizeUnitError
from kb.tokens import token_count

LOG = logging.getLogger(__name__)
CLASSES = {"class_declaration", "abstract_class_declaration"}
FUNCTIONS = {"function_declaration", "generator_function_declaration"}
LITERALS = {"string", "template_string", "regex", "regex_pattern", "jsx_text"}
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def walk(node):
    pending = [node]
    while pending:
        current = pending.pop()
        yield current
        pending.extend(reversed(current.named_children))


def source(data, node):
    return data[node.start_byte : node.end_byte].decode("utf-8") if node is not None else ""


def canonical(data, node):
    pending, tokens = [node], []
    while pending:
        item = pending.pop()
        if item.type in LITERALS:
            tokens.append(source(data, item))
        elif item.type == "comment":
            tokens.append(" ".join(source(data, item).split()))
        elif not item.children:
            tokens.append(source(data, item))
        else:
            pending.extend(reversed(item.children))
    return "\x1f".join(tokens)


def end_line(node):
    return node.end_point.row + (1 if node.end_point.column else 0)


def literal(data, node):
    if node is None or node.type != "string":
        return None
    try:
        value = ast.literal_eval(source(data, node))
        return value if isinstance(value, str) else None
    except (ValueError, SyntaxError):
        return None


@dataclass(frozen=True)
class UrlScope:
    """Names visible while evaluating one URL expression."""

    constants: dict  # class field -> value node
    parameters: frozenset  # argument-derived names become path variables
    locals: dict  # top-level `const` declared once in the method body -> value node
    shadowed: frozenset  # every name bound by an enclosing function (blocks imports)
    modules: dict  # local import binding -> (module path, exported name)


class TypeScriptChunker:
    version = 2  # v2: imported constants, local consts and Angular environment URLs.

    def __init__(self, settings=None, *, branch="main", groups=None, related_files=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)
        self.related_files = dict(related_files or {})
        self.dependencies: set[str] = set()
        self._module_cache = {}

    def matches(self, path):
        return path.lower().endswith((".ts", ".tsx", ".html")) and not excluded(path)

    def _make(
        self,
        repo,
        path,
        sha,
        node,
        data,
        *,
        nkey,
        kind,
        content=None,
        canonical_text=None,
        parent_id=None,
        part=1,
        embed_extra="",
    ):
        return self.builder.make(
            repo,
            path,
            sha,
            nkey=nkey,
            kind=kind,
            content=source(data, node) if content is None else content,
            start_line=node.start_point.row + 1,
            end_line=max(node.start_point.row + 1, end_line(node)),
            language="TypeScript",
            parent_id=parent_id,
            part=part,
            embed_extra=embed_extra,
            canonical=canonical(data, node) if canonical_text is None else canonical_text,
        )

    def _imports(self, root, data):
        http, inject, components = set(), set(), set()
        for node in root.named_children:
            if node.type != "import_statement":
                continue
            package = literal(data, node.child_by_field_name("source"))
            for spec in walk(node):
                if spec.type != "import_specifier":
                    continue
                name = source(data, spec.child_by_field_name("name"))
                alias = source(data, spec.child_by_field_name("alias")) or name
                if package == "@angular/common/http" and name == "HttpClient":
                    http.add(alias)
                elif package == "@angular/core" and name == "inject":
                    inject.add(alias)
                elif package == "@angular/core" and name == "Component":
                    components.add(alias)
        return http, inject, components

    def _http_fields(self, members, data, http_types, inject_names):
        names = set()
        for member in members:
            if any(child.type == "static" for child in member.children):
                continue
            kind = member.type
            if (
                kind == "method_definition"
                and source(data, member.child_by_field_name("name")) == "constructor"
            ):
                params = member.child_by_field_name("parameters")
                for param in params.named_children if params is not None else []:
                    annotation = source(data, param.child_by_field_name("type")).lstrip(":").strip()
                    modifiers = {
                        source(data, child)
                        for child in param.children
                        if child.type in {"accessibility_modifier", "readonly"}
                    }
                    if annotation in http_types and modifiers:
                        name = param.child_by_field_name("pattern")
                        if name is not None and name.type == "identifier":
                            names.add(source(data, name))
            elif kind == "public_field_definition":
                name = member.child_by_field_name("name")
                if name is None or name.type != "property_identifier":
                    continue
                annotation = source(data, member.child_by_field_name("type")).lstrip(":").strip()
                value = member.child_by_field_name("value")
                injected = False
                if value is not None and value.type == "call_expression":
                    function = source(data, value.child_by_field_name("function"))
                    args = value.child_by_field_name("arguments")
                    injected = (
                        function in inject_names
                        and args is not None
                        and len(args.named_children) == 1
                        and source(data, args.named_children[0]) in http_types
                    )
                if annotation in http_types or injected:
                    names.add(source(data, name))
        return names

    def _this_field(self, data, node):
        if node is None or node.type != "member_expression":
            return None
        if source(data, node.child_by_field_name("object")) != "this":
            return None
        name = node.child_by_field_name("property")
        return (
            source(data, name) if name is not None and name.type == "property_identifier" else None
        )

    def _constant_fields(self, members, data):
        values, blocked = {}, set()
        for member in members:
            if any(child.type == "static" for child in member.children):
                continue
            if member.type == "public_field_definition":
                name = source(data, member.child_by_field_name("name"))
                value = member.child_by_field_name("value")
                if name and value is not None:
                    values[name] = value
        for member in members:
            if any(child.type == "static" for child in member.children):
                continue
            constructor = source(data, member.child_by_field_name("name")) == "constructor"
            body = member.child_by_field_name("body")
            if body is None:
                value = member.child_by_field_name("value")
                body = value.child_by_field_name("body") if value is not None else None
            if body is None:
                continue
            for node in walk(body):
                if node.type not in {
                    "assignment_expression",
                    "augmented_assignment_expression",
                    "update_expression",
                }:
                    continue
                left = node.child_by_field_name("left") or node.child_by_field_name("argument")
                if left is None:
                    continue
                assigned = {self._this_field(data, child) for child in walk(left)} - {None}
                direct = self._this_field(data, left)
                statement = node.parent
                unconditional = (
                    constructor
                    and node.type == "assignment_expression"
                    and direct
                    and statement.type == "expression_statement"
                    and statement.parent == body
                )
                if unconditional and direct not in values and direct not in blocked:
                    values[direct] = node.child_by_field_name("right")
                else:
                    blocked.update(assigned)
        return {name: value for name, value in values.items() if name not in blocked}

    def _imported(self, scope, name, prop=None):
        """Resolve an exported string const or one string property of an exported object."""
        binding = scope.modules.get(name)
        if binding is None:
            return None
        module, exported = binding
        # Recorded even when unresolved, so adding or editing the module re-parses this file.
        self.dependencies.add(module)
        text = self.related_files.get(module)
        if text is None:
            return None
        cache_key = (module, text)
        if cache_key not in self._module_cache:
            if len(self._module_cache) >= 64:
                self._module_cache.clear()
            self._module_cache[cache_key] = ts_scope.module_constants(text)
        value = self._module_cache[cache_key].get(exported)
        if prop is None:
            return value if isinstance(value, str) else None
        return value.get(prop) if isinstance(value, dict) else None

    def _field_scope(self, scope, data, node):
        # Field initializers see module bindings, never a method's arguments or locals.
        return UrlScope(
            scope.constants,
            frozenset(),
            {},
            frozenset(ts_scope.enclosing_declared(node, data)),
            scope.modules,
        )

    def _url_value(self, data, node, scope, seen=frozenset(), depth=0):
        if node is None or depth > 16:
            return None
        if node.type == "string":
            return literal(data, node)
        if node.type == "identifier":
            name = source(data, node)
            if name in scope.parameters:
                return "{" + name + "}"
            if name in scope.locals:
                if ("local", name) in seen:
                    return None
                value = scope.locals[name]
                if ts_scope.root_identifier(value, data) in scope.parameters:
                    return "{" + name + "}"  # e.g. `const ownerId = pet.owner.id`
                return self._url_value(data, value, scope, seen | {("local", name)}, depth + 1)
            if name in scope.shadowed:
                return None
            return self._imported(scope, name)
        field = self._this_field(data, node)
        if field is not None:
            if field not in scope.constants or field in seen:
                return None
            value = scope.constants[field]
            return self._url_value(
                data, value, self._field_scope(scope, data, value), seen | {field}, depth + 1
            )
        if node.type == "member_expression":
            target = node.child_by_field_name("object")
            prop = node.child_by_field_name("property")
            if (
                target is None
                or target.type != "identifier"
                or prop is None
                or prop.type != "property_identifier"
            ):
                return None
            name = source(data, target)
            if name in scope.parameters or name in scope.locals or name in scope.shadowed:
                return None
            return self._imported(scope, name, source(data, prop))
        if node.type == "parenthesized_expression" and len(node.named_children) == 1:
            return self._url_value(data, node.named_children[0], scope, seen, depth + 1)
        if node.type == "binary_expression":
            operator = source(data, node.child_by_field_name("operator"))
            if operator != "+":
                return None
            left = self._url_value(data, node.child_by_field_name("left"), scope, seen, depth + 1)
            right = self._url_value(data, node.child_by_field_name("right"), scope, seen, depth + 1)
            return left + right if left is not None and right is not None else None
        if node.type == "template_string":
            pieces = []
            for child in node.named_children:
                if child.type == "string_fragment":
                    pieces.append(source(data, child))
                elif child.type == "template_substitution":
                    if len(child.named_children) != 1:
                        return None
                    value = self._url_value(data, child.named_children[0], scope, seen, depth + 1)
                    if value is None:
                        return None
                    pieces.append(value)
                else:
                    return None
            return "".join(pieces)
        return None

    def _url(self, data, node, scope):
        value = self._url_value(data, node, scope)
        if not value or any(character.isspace() for character in value):
            return None
        try:
            parsed = urlsplit(value)
        except ValueError:
            return None
        if parsed.scheme and parsed.scheme not in {"http", "https"}:
            return None
        return parsed.path if parsed.path.startswith("/") else None

    def _http_edges(self, repo, path, nkey, body, data, fields, constants, parameters, modules):
        scope = UrlScope(
            constants,
            frozenset(parameters),
            ts_scope.top_level_consts(body, data),
            frozenset(parameters) | frozenset(ts_scope.enclosing_declared(body, data)),
            modules,
        )
        edges, pending = [], [body]
        while pending:
            node = pending.pop()
            if node is not body and node.type in CLASSES | FUNCTIONS | {"function_expression"}:
                continue
            pending.extend(reversed(node.named_children))
            if node.type != "call_expression":
                continue
            function = node.child_by_field_name("function")
            if function is None or function.type != "member_expression":
                continue
            method = source(data, function.child_by_field_name("property"))
            receiver = function.child_by_field_name("object")
            if (
                method not in HTTP_METHODS
                or receiver is None
                or receiver.type != "member_expression"
            ):
                continue
            if source(data, receiver.child_by_field_name("object")) != "this":
                continue
            if source(data, receiver.child_by_field_name("property")) not in fields:
                continue
            args = node.child_by_field_name("arguments")
            if args is None or not args.named_children:
                continue
            url = self._url(data, args.named_children[0], scope)
            if url is not None:
                edges.append(
                    Edge(
                        src_key=nkey,
                        rel="calls_api",
                        dst_key=f"api:{method.upper()} {url}",
                        repo=repo,
                        path=path,
                    )
                )
        return edges

    def _template(self, declaration, data, path, component_names):
        container = (
            declaration.parent if declaration.parent.type == "export_statement" else declaration
        )
        decorators = [child for child in container.named_children if child.type == "decorator"]
        for decorator in decorators:
            for call in walk(decorator):
                if (
                    call.type != "call_expression"
                    or source(data, call.child_by_field_name("function")) not in component_names
                ):
                    continue
                args = call.child_by_field_name("arguments")
                if args is None:
                    continue
                for pair in walk(args):
                    if (
                        pair.type != "pair"
                        or source(data, pair.child_by_field_name("key")) != "templateUrl"
                    ):
                        continue
                    name = literal(data, pair.child_by_field_name("value"))
                    if (
                        not name
                        or name.startswith(("/", "\\"))
                        or "\\" in name
                        or any(ord(character) < 32 for character in name)
                    ):
                        continue
                    try:
                        parsed = urlsplit(name)
                    except ValueError:
                        continue
                    if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
                        continue
                    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), name))
                    if resolved == ".." or resolved.startswith("../"):
                        continue
                    self.dependencies.add(resolved)
                    template = self.related_files.get(resolved)
                    if template is not None:
                        return resolved, template
        return None, ""

    def _emit_method(self, repo, path, sha, node, data, nkey, parent_id, body, part=1):
        try:
            return [
                self._make(
                    repo,
                    path,
                    sha,
                    node,
                    data,
                    nkey=nkey,
                    kind="method",
                    parent_id=parent_id,
                    part=part,
                )
            ]
        except OversizeUnitError:
            if body is None or body.type != "statement_block" or not body.named_children:
                raise
        prefix = data[node.start_byte : body.start_byte].decode()
        suffix = data[body.end_byte : node.end_byte].decode()
        groups, current = [], []

        def build(children, number):
            content = (
                prefix
                + "{\n"
                + "\n".join(source(data, child) for child in children)
                + "\n}"
                + suffix
            )
            normalized = (
                canonical_source(prefix)
                + "{"
                + "\x1f".join(canonical(data, child) for child in children)
                + "}"
                + canonical_source(suffix)
            )
            return self._make(
                repo,
                path,
                sha,
                node,
                data,
                nkey=nkey,
                kind="method",
                content=content,
                canonical_text=normalized,
                parent_id=parent_id,
                part=number,
            )

        for child in body.named_children:
            try:
                candidate = build(current + [child], part + len(groups))
                fits = token_count(candidate.embed_text) <= self.builder.settings.target_max
            except OversizeUnitError:
                fits = False
            if current and not fits:
                groups.append(build(current, part + len(groups)))
                current = []
            # An indivisible statement is checked independently and never truncated.
            build([child], part + len(groups))
            current.append(child)
        if current:
            groups.append(build(current, part + len(groups)))
        return groups

    def _class(self, repo, path, sha, node, data, imports, modules):
        name = source(data, node.child_by_field_name("name"))
        body = node.child_by_field_name("body")
        if not name or body is None:
            return [], []
        key = f"ts:{path}#{name}"
        members = body.named_children
        declaration = node.parent if node.parent.type == "export_statement" else node
        start = declaration.start_byte
        header = data[start : body.start_byte].decode() + "{\n"
        outlines, routines = [], []
        implemented = {
            source(data, m.child_by_field_name("name"))
            for m in members
            if m.type == "method_definition" and m.child_by_field_name("body") is not None
        }
        for member in members:
            member_body = member.child_by_field_name("body")
            value = member.child_by_field_name("value")
            if (
                member.type == "public_field_definition"
                and value is not None
                and value.type == "arrow_function"
            ):
                member_body = value.child_by_field_name("body")
                routines.append((member, member_body))
            elif member.type == "method_definition":
                routines.append((member, member_body))
            elif member.type in {"method_signature", "abstract_method_signature"}:
                if source(data, member.child_by_field_name("name")) not in implemented:
                    routines.append((member, None))
            elif member.type not in {"public_field_definition", "comment", "index_signature"}:
                continue
            snippet = (
                data[member.start_byte : member_body.start_byte].decode().rstrip() + ";"
                if member_body is not None
                else source(data, member)
            )
            outlines.append(snippet)
        template_path, template = self._template(node, data, path, imports[2])
        content = header + "\n".join(outlines) + "\n}"
        extra = "\nTemplate: " + template_path + "\n" + template if template_path else ""
        outline = self._make(
            repo,
            path,
            sha,
            declaration,
            data,
            nkey=key,
            kind="class_outline",
            content=content,
            canonical_text=canonical_source(content) + "\x1e" + template,
            embed_extra=extra,
        )
        chunks, edges, parts = [outline], [], Counter()
        if template_path:
            edges.append(
                Edge(
                    src_key=key,
                    rel="has_template",
                    dst_key=f"ts:{template_path}#template",
                    repo=repo,
                    path=path,
                )
            )
        fields = self._http_fields(members, data, imports[0], imports[1])
        constants = self._constant_fields(members, data)
        for member, member_body in routines:
            member_name = source(data, member.child_by_field_name("name"))
            if not member_name:
                continue
            method_key = f"{key}.{member_name}"
            emitted = self._emit_method(
                repo,
                path,
                sha,
                member,
                data,
                method_key,
                outline.chunk_id,
                member_body,
                parts[method_key] + 1,
            )
            chunks.extend(emitted)
            parts[method_key] += len(emitted)
            if (
                member_body is not None
                and not member.has_error
                and not any(child.type == "static" for child in member.children)
            ):
                params = member.child_by_field_name("parameters")
                value = member.child_by_field_name("value")
                if params is None and value is not None:
                    params = value.child_by_field_name("parameters")
                parameters = (
                    {
                        source(data, param.child_by_field_name("pattern"))
                        for param in params.named_children
                        if param.child_by_field_name("pattern") is not None
                    }
                    if params is not None
                    else set()
                )
                edges.extend(
                    self._http_edges(
                        repo,
                        path,
                        method_key,
                        member_body,
                        data,
                        fields,
                        constants,
                        parameters,
                        modules,
                    )
                )
        return chunks, edges

    def parse(self, repo, path, text, sha):
        self.dependencies.clear()
        if not self.matches(path) or excluded(path, text) or not text.strip():
            return [], []
        data = text.encode("utf-8")
        if len(data) > 2_000_000:
            raise ValueError("TypeScript input exceeds the parser size budget")
        language = (
            "html"
            if path.lower().endswith(".html")
            else "tsx"
            if path.lower().endswith(".tsx")
            else "typescript"
        )
        root = get_parser(language).parse(data).root_node
        errors = set()
        if root.has_error:
            for node in walk(root):
                if node.type == "ERROR" or node.is_missing:
                    errors.update(
                        range(node.start_point.row, max(node.start_point.row + 1, end_line(node)))
                    )
        if len(errors) / max(1, len(text.splitlines())) > 0.2:
            LOG.warning("TypeScript parser fallback for %s", path)
            return [
                self._make(
                    repo,
                    path,
                    sha,
                    node,
                    data,
                    nkey=f"ts:{path}#fallback-{index}",
                    kind="parse_fallback",
                )
                for index, node in enumerate(root.named_children, 1)
            ], []
        if language == "html":
            lines = text.splitlines()
            nonblank = [index for index, line in enumerate(lines) if line.strip()]
            return [
                self.builder.make(
                    repo,
                    path,
                    sha,
                    nkey=f"ts:{path}#template",
                    kind="template",
                    content=text.strip(),
                    start_line=nonblank[0] + 1,
                    end_line=nonblank[-1] + 1,
                    language="HTML",
                    canonical=text.strip(),
                )
            ], []
        imports = self._imports(root, data)
        modules = ts_scope.module_bindings(root, data, path)
        pending, chunks, edges = list(reversed(root.named_children)), [], []
        while pending:
            node = pending.pop()
            if node.type == "export_statement":
                pending.extend(
                    reversed([child for child in node.named_children if child.type != "decorator"])
                )
            elif node.type in CLASSES:
                found, links = self._class(repo, path, sha, node, data, imports, modules)
                chunks.extend(found)
                edges.extend(links)
            elif node.type in FUNCTIONS | {
                "interface_declaration",
                "type_alias_declaration",
                "enum_declaration",
            }:
                name = source(data, node.child_by_field_name("name"))
                if name:
                    key = f"ts:{path}#{name}"
                    if node.type in FUNCTIONS:
                        chunks.extend(
                            self._emit_method(
                                repo,
                                path,
                                sha,
                                node,
                                data,
                                key,
                                None,
                                node.child_by_field_name("body"),
                            )
                        )
                    else:
                        chunks.append(
                            self._make(
                                repo,
                                path,
                                sha,
                                node,
                                data,
                                nkey=key,
                                kind="interface"
                                if node.type == "interface_declaration"
                                else "type",
                            )
                        )
            elif node.type in {"lexical_declaration", "variable_declaration"}:
                for declarator in node.named_children:
                    annotation = source(data, declarator.child_by_field_name("type"))
                    name = source(data, declarator.child_by_field_name("name"))
                    if name and ("Routes" in annotation or name == "routes"):
                        chunks.append(
                            self._make(
                                repo,
                                path,
                                sha,
                                declarator,
                                data,
                                nkey=f"ts:{path}#{name}",
                                kind="route_config",
                            )
                        )
        return chunks, edges

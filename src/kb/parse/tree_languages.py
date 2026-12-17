"""Thin Kotlin/JavaScript declaration adapters over the common structural splitter.

These adapters expose source units and containment, not semantic call/API resolution.
Grammar recovery is explicitly tagged as parse_fallback and carries no guessed symbols.
"""

import logging
from collections import Counter

from tree_sitter_language_pack import get_parser

from kb.parse.common import ChunkBuilder, canonical_source, excluded
from kb.parse.structural import partition_syntax, syntax_span
from kb.tokens import token_count

LOG = logging.getLogger(__name__)
CLASSES = {"class_declaration", "object_declaration", "companion_object"}
FUNCTIONS = {"function_declaration", "generator_function_declaration", "method_definition"}
LITERALS = {
    "string",
    "string_literal",
    "multiline_string_literal",
    "template_string",
    "regex",
    "jsx_text",
    "character_literal",
}


def _source(data, node):
    return data[node.start_byte : node.end_byte].decode() if node is not None else ""


def _fingerprint(data, node):
    """Retain tree structure (including JS ASI) and literal bytes; ignore layout gaps."""
    if node.type in LITERALS:
        return node.type + ":" + _source(data, node)
    if "comment" in node.type:
        return node.type + ":" + " ".join(_source(data, node).split())
    if not node.children:
        return node.type + ":" + _source(data, node)
    return node.type + "[" + "\x1e".join(_fingerprint(data, c) for c in node.children) + "]"


def _body(node):
    return node.child_by_field_name("body") or next(
        (
            c
            for c in node.named_children
            if c.type in {"class_body", "enum_class_body", "function_body"}
        ),
        None,
    )


def _name(node, data):
    field = node.child_by_field_name("name")
    if field is not None and field.type in {
        "identifier",
        "property_identifier",
        "private_property_identifier",
    }:
        return _source(data, field)
    if node.type == "companion_object":
        return next(
            (_source(data, c) for c in node.named_children if c.type == "type_identifier"),
            "Companion",
        )
    return next(
        (
            _source(data, c)
            for c in node.named_children
            if c.type in {"simple_identifier", "type_identifier"}
        ),
        None,
    )


class _TreeChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)
        self.dependencies = set()

    def matches(self, path):
        return path.lower().endswith(self.extensions) and not excluded(path)

    def parse(self, repo, path, text, sha):
        if not self.matches(path) or excluded(path, text) or not text.strip():
            return [], []
        data = text.encode()
        if len(data) > 2_000_000:
            raise ValueError("Source input exceeds the parser size budget")
        parser = get_parser(self.grammar)
        root = parser.parse(data).root_node
        chunks, keys, counts = [], set(), Counter()
        base = f"{self.prefix}:{path}#"

        def emit(node, key, kind, parent=None, *, rendered=None):
            if key in keys:
                raise ValueError("Source declarations have ambiguous duplicate identities")
            keys.add(key)
            header = (
                f"Repository: {repo}\nPath: {path}\nLanguage: {self.language}\n"
                f"Symbol: {key}\nKind: {kind}\n\n"
            )
            original = data if rendered is None else rendered.encode()
            target = node if rendered is None else parser.parse(original).root_node
            digest = (
                _fingerprint(data, node)
                if rendered is None and kind != "parse_fallback"
                else (canonical_source(rendered) if rendered is not None else text)
            )
            ranges = partition_syntax(
                syntax_span(target),
                original,
                lambda b: token_count(header + b.decode()) <= self.builder.settings.hard_max,
                merge_fits=lambda b: (
                    token_count(header + b.decode()) <= self.builder.settings.target_max
                ),
            )
            for part, (start, end) in enumerate(ranges, 1):
                content = original[start:end].decode()
                first = (
                    data.count(b"\n", 0, start) + 1
                    if rendered is None
                    else node.start_point.row + 1
                )
                last = (
                    data.count(b"\n", 0, end - 1) + 1
                    if rendered is None
                    else node.end_point.row + (1 if node.end_point.column else 0)
                )
                chunks.append(
                    self.builder.make(
                        repo,
                        path,
                        sha,
                        nkey=key,
                        kind=kind,
                        content=content,
                        start_line=first,
                        end_line=max(first, last),
                        part=part,
                        language=self.language,
                        parent_id=self.builder.identity(repo, path, parent) if parent else None,
                        canonical=digest + ("\n" + content if len(ranges) > 1 else ""),
                    )
                )

        if root.has_error:
            LOG.warning("%s grammar recovery for %s", self.language, path)
            emit(root, base + "syntax", "parse_fallback")
            return chunks, []

        def function_name(node, name):
            if self.grammar != "kotlin":
                modifier = next((c.type for c in node.children if c.type in {"get", "set"}), None)
                return (modifier + ":" if modifier else "") + name
            params = next(
                (c for c in node.named_children if c.type == "function_value_parameters"), None
            )
            types = []
            for parameter in params.named_children if params is not None else []:
                if parameter.type == "parameter":
                    types.append(
                        "".join(
                            _source(data, c)
                            for c in parameter.named_children
                            if c.type != "simple_identifier"
                        ).replace(" ", "")
                    )
            receiver = node.child_by_field_name("receiver")
            return (
                ((_source(data, receiver).replace(" ", "") + ".") if receiver else "")
                + name
                + "("
                + ",".join(types)
                + ")"
            )

        def visit(node, scope="", parent=None, wrapper=None):
            if node.type == "export_statement":
                declared = node.child_by_field_name("declaration")
                if declared is not None:
                    visit(declared, scope, parent, wrapper=node)
                    return
            actual = wrapper or node
            name = _name(node, data)
            if node.type in CLASSES and name:
                qualified = (scope + "." if scope else "") + name
                key, body = base + qualified, _body(node)
                if body is None:
                    emit(actual, key, "class_outline", parent)
                    return
                signatures = []
                for child in body.named_children:
                    if child.type in FUNCTIONS:
                        nested_body = _body(child)
                        signatures.append(
                            data[
                                child.start_byte : nested_body.start_byte
                                if nested_body
                                else child.end_byte
                            ]
                            .decode()
                            .strip()
                        )
                rendered = (
                    data[actual.start_byte : body.start_byte].decode().strip()
                    + "\n// Member signatures (outline):\n"
                    + "\n".join(signatures)
                )
                emit(actual, key, "class_outline", parent, rendered=rendered)
                for child in body.named_children:
                    visit(child, qualified, key)
                return
            if node.type in FUNCTIONS and name:
                qualified = (scope + "." if scope else "") + function_name(node, name)
                emit(actual, base + qualified, "method" if parent else "function", parent)
                return
            if node.type in {"lexical_declaration", "variable_declaration"}:
                declarations = [c for c in node.named_children if c.type == "variable_declarator"]
                if len(declarations) == 1:
                    value = declarations[0].child_by_field_name("value")
                    binding = _name(declarations[0], data)
                    if (
                        binding
                        and value is not None
                        and value.type
                        in {"arrow_function", "function_expression", "generator_function"}
                    ):
                        emit(
                            actual,
                            base + (scope + "." if scope else "") + binding,
                            "method" if parent else "function",
                            parent,
                        )
                        return
            # Properties, initializers, imports, comments and DSL statements remain source data.
            # Positional fallback keys intentionally do not imply resolved semantic symbols.
            counts[scope, node.type] += 1
            label = (scope + "." if scope else "") + f"{node.type}-{counts[scope, node.type]}"
            emit(actual, base + label, "source_unit", parent)

        for child in root.named_children:
            visit(child)
        return chunks, []


class KotlinChunker(_TreeChunker):
    grammar, language, prefix = "kotlin", "Kotlin", "kt"
    extensions = (".kt", ".kts")


class JavaScriptChunker(_TreeChunker):
    grammar, language, prefix = "javascript", "JavaScript", "js"
    extensions = (".js", ".jsx", ".mjs", ".cjs")

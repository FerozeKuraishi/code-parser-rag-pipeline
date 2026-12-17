"""Python source units with concrete-tree splitting and structure-preserving identities."""

import ast
import copy
import io
import textwrap
import tokenize
import warnings
from collections import Counter
from pathlib import PurePosixPath

from tree_sitter_language_pack import get_parser

from kb.parse.common import ChunkBuilder, canonical_source, excluded
from kb.parse.python_sqlite import extract_sqlite
from kb.parse.structural import SyntaxSpan, partition_syntax, syntax_span
from kb.tokens import token_count


def module_name(path):
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[0] == "src":
        parts.pop(0)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) or "__init__"


def parse_python(text):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            return ast.parse(text, type_comments=True)
    except (SyntaxError, ValueError, RecursionError):
        raise ValueError("Python syntax is unsupported or invalid") from None


def definitions(tree):
    """Yield definitions with lexical names, without executing imports or decorators."""
    found = []

    def visit(node, scope, parent):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = ".".join([*scope, node.name])
            found.append((node, name, parent))
            scope, parent = [*scope, node.name], name
        for child in ast.iter_child_nodes(node):
            visit(child, scope, parent)

    visit(tree, [], None)
    return found


class _Outline(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        node.body = [ast.Pass()]
        return node

    visit_AsyncFunctionDef = visit_FunctionDef


def outline(tree):
    clone = _Outline().visit(copy.deepcopy(tree))
    # Top-level executable statements are independently indexed source units.
    if isinstance(clone, ast.Module):
        clone.body = [
            n
            for n in clone.body
            if isinstance(
                n, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            )
            or (
                isinstance(n, ast.Expr)
                and isinstance(n.value, ast.Constant)
                and isinstance(n.value.value, str)
            )
        ]
    ast.fix_missing_locations(clone)
    return clone


class PythonChunker:
    version = 2  # v2: explicit SQLite literal declarations with original Python citations.

    def __init__(self, settings=None, *, branch="main", groups=None, documents=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)
        self.documents = documents or {}
        self.dependencies = set()
        self._links = None
        self.sql_coverage = {}

    def matches(self, path):
        return path.lower().endswith(".py") and not excluded(path)

    def parse(self, repo, path, text, sha):
        self.sql_coverage = {}
        if not self.matches(path) or excluded(path, text) or not text.strip():
            return [], []
        data = text.encode("utf-8")
        if len(data) > 2_000_000:
            raise ValueError("Python input exceeds the parser size budget")
        tree = parse_python(text)
        concrete = get_parser("python").parse(data).root_node
        if concrete.has_error:
            raise ValueError("Python syntax tree contains unsupported syntax")
        offsets, cursor = [], 0
        for line in data.splitlines(keepends=True):
            offsets.append(cursor)
            cursor += len(line)
        offsets.append(cursor)
        module = module_name(path)
        base = f"py:{module}"
        records = definitions(tree)
        names = [name for _, name, _ in records]
        if len(names) != len(set(names)):
            raise ValueError("Python definitions have ambiguous duplicate identities")
        nodes = {}
        pending = [concrete]
        while pending:
            node = pending.pop()
            if node.type in {"function_definition", "class_definition"}:
                nodes[node.start_point.row + 1, node.start_point.column] = node
            pending.extend(node.named_children)
        chunks = []

        def make(key, kind, content, start_line, end_line, part=1, parent=None, canonical=None):
            return self.builder.make(
                repo,
                path,
                sha,
                nkey=key,
                kind=kind,
                content=content,
                start_line=start_line,
                end_line=end_line,
                part=part,
                parent_id=self.builder.identity(repo, path, parent) if parent else None,
                canonical=canonical,
                language="Python",
            )

        def emit_outline(node, key, kind, parent=None):
            shaped = outline(node)
            rendered = ast.unparse(shaped) + "\n"
            if not rendered.strip():
                rendered = "# Python module\n"
            synthetic = rendered.encode()
            root = get_parser("python").parse(synthetic).root_node
            first = getattr(node, "lineno", 1)
            last = getattr(node, "end_lineno", len(text.splitlines()))
            canonical = ast.dump(shaped, include_attributes=False)
            spans = partition_syntax(
                syntax_span(root),
                synthetic,
                lambda b: (
                    token_count(_header(key, kind) + b.decode()) <= self.builder.settings.hard_max
                ),
                merge_fits=lambda b: (
                    token_count(_header(key, kind) + b.decode()) <= self.builder.settings.target_max
                ),
            )
            for part, (start, end) in enumerate(spans, 1):
                fragment = synthetic[start:end].decode()
                chunks.append(
                    make(
                        key,
                        kind,
                        fragment,
                        first,
                        last,
                        part,
                        parent,
                        canonical + "\n" + canonical_source(fragment),
                    )
                )

        def _header(key, kind):
            return (
                f"Repository: {repo}\nPath: {path}\nLanguage: Python\n"
                f"Symbol: {key}\nKind: {kind}\n\n"
            )

        def emit_source(node, key, kind, parent, concrete_node=None):
            first = min([node.lineno, *[d.lineno for d in getattr(node, "decorator_list", [])]])
            start = offsets[first - 1]
            end = offsets[node.end_lineno - 1] + node.end_col_offset
            concrete_node = concrete_node or nodes.get((node.lineno, node.col_offset))
            if concrete_node is not None:
                if concrete_node.parent and concrete_node.parent.type == "decorated_definition":
                    concrete_node = concrete_node.parent
                node_span = syntax_span(concrete_node)
                span = SyntaxSpan(start, end, node_span.children)
            else:
                # Module-level assignments and control statements are direct concrete children.
                concrete_node = next(
                    (n for n in concrete.named_children if n.start_point.row + 1 == node.lineno),
                    None,
                )
                if concrete_node is None:
                    raise ValueError("Python source unit has no concrete syntax range")
                node_span = syntax_span(concrete_node)
                span = SyntaxSpan(start, end, node_span.children)
            body = concrete_node.child_by_field_name("body")
            if concrete_node.type == "decorated_definition":
                definition = concrete_node.child_by_field_name("definition")
                body = definition.child_by_field_name("body") if definition else None
            signature = data[start : body.start_byte].decode().rstrip() if body is not None else ""
            raw = data[start:end].decode()
            canonical = ast.dump(node, include_attributes=False)
            try:
                comments = [
                    t.string
                    for t in tokenize.generate_tokens(io.StringIO(textwrap.dedent(raw)).readline)
                    if t.type == tokenize.COMMENT
                ]
            except (tokenize.TokenError, IndentationError):
                comments = []
            canonical += "\n" + "\n".join(" ".join(c.split()) for c in comments)

            def fragment(b):
                return (
                    f"# Enclosing definition (context only):\n{signature}\n# Source fragment:\n"
                    if signature
                    else ""
                ) + b.decode()

            if token_count(_header(key, kind) + raw) <= self.builder.settings.hard_max:
                chunks.append(
                    make(key, kind, raw, first, node.end_lineno, parent=parent, canonical=canonical)
                )
                return
            spans = partition_syntax(
                span,
                data,
                lambda b: (
                    token_count(_header(key, kind) + fragment(b)) <= self.builder.settings.hard_max
                ),
                merge_fits=lambda b: (
                    token_count(_header(key, kind) + fragment(b))
                    <= self.builder.settings.target_max
                ),
            )
            for part, (begin, stop) in enumerate(spans, 1):
                content = fragment(data[begin:stop])
                chunks.append(
                    make(
                        key,
                        kind,
                        content,
                        data.count(b"\n", 0, begin) + 1,
                        data.count(b"\n", 0, max(begin, stop - 1)) + 1,
                        part,
                        parent,
                        canonical + "\n" + canonical_source(data[begin:stop].decode()),
                    )
                )

        emit_outline(tree, base, "module_outline")
        for node, name, parent in records:
            key = f"{base}.{name}"
            parent_key = f"{base}.{parent}" if parent else base
            if isinstance(node, ast.ClassDef):
                emit_outline(node, key, "class_outline", parent_key)
            else:
                emit_source(
                    node,
                    key,
                    "method"
                    if parent
                    and any(isinstance(n, ast.ClassDef) and q == parent for n, q, _ in records)
                    else "function",
                    parent_key,
                )
        used_keys = {c.nkey for c in chunks}
        assignments = Counter()
        for index, node in enumerate(tree.body):
            if isinstance(
                node,
                (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
            ):
                continue
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                continue
            bindings = [
                n.id
                for n in ast.walk(node)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
            ]
            label = (
                bindings[0]
                if isinstance(node, (ast.Assign, ast.AnnAssign)) and bindings
                else f"__block_{index + 1}"
            )
            assignments[label] += 1
            key = f"{base}.{label}"
            if key in used_keys:
                key += f"#assignment-{assignments[label]}"
            used_keys.add(key)
            emit_source(
                node,
                key,
                "constant" if isinstance(node, (ast.Assign, ast.AnnAssign)) else "module_block",
                base,
            )
        from kb.parse.python_links import PythonLinks

        if self.documents.get(path) == text:
            if self._links is None:
                self._links = PythonLinks(self.documents)
            links = self._links
        else:
            links = PythonLinks({**self.documents, path: text})
        edges, self.dependencies = links.extract(repo, path, tree, records)
        sql_chunks, sql_edges, self.sql_coverage = extract_sqlite(
            self.builder, repo, path, text, sha, tree, records, module
        )
        chunks.extend(sql_chunks)
        edges.extend(sql_edges)
        return chunks, edges

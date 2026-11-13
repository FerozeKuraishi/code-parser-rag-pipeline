"""Private parser subprocess: bounded resources and source-free diagnostics."""

import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from kb.config import Chunking
from kb.models import Edge
from kb.parse.common import ChunkBuilder
from kb.parse.java import OversizeUnitError
from kb.parse.plsql_units import collect_units
from kb.tokens import token_count

MANIFEST_SHA256 = "1c9263da16832edbfea49a8c2b530b943a07deed09dd736feac098a08d9d4ca0"
ROUTINES = {
    "procedure_body",
    "function_body",
    "create_procedure_body",
    "create_function_body",
    "create_trigger",
}


def name_parts(value):
    return re.findall(r'"(?:""|[^"])*"|[^.]+', value)


def sql_name(value):
    return ".".join(
        piece if piece.startswith('"') else piece.upper() for piece in name_parts(value)
    )


def walk(ctx):
    stack = [ctx]
    while stack:
        node = stack.pop()
        if hasattr(node, "getRuleIndex"):
            yield node
            stack.extend(reversed(getattr(node, "children", None) or []))


def parse(payload):
    from antlr4 import CommonTokenStream, InputStream
    from antlr4.error.ErrorListener import ErrorListener
    from antlr4.error.ErrorStrategy import BailErrorStrategy

    directory = Path(__file__).with_name("_plsql")
    manifest_bytes = (directory / "manifest.json").read_bytes()
    if hashlib.sha256(manifest_bytes).hexdigest() != MANIFEST_SHA256:
        raise ValueError("Generated parser manifest integrity check failed")
    manifest = json.loads(manifest_bytes)
    for name, expected in manifest["files"].items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Generated parser integrity check failed")
    from kb.parse._plsql.PlSqlLexer import PlSqlLexer
    from kb.parse._plsql.PlSqlParser import PlSqlParser

    class QuietErrors(ErrorListener):
        def syntaxError(self, *args):
            raise ValueError("Invalid PL/SQL")

    text = payload["text"]
    lexer = PlSqlLexer(InputStream(text))
    lexer.removeErrorListeners()
    lexer.addErrorListener(QuietErrors())
    tokens = CommonTokenStream(lexer)
    tokens.fill()
    if len(tokens.tokens) > 50_000:
        raise ValueError("PL/SQL token limit exceeded")
    parser = PlSqlParser(tokens)
    parser.removeErrorListeners()
    parser.addErrorListener(QuietErrors())
    parser._errHandler = BailErrorStrategy()
    root = parser.sql_script()
    units = collect_units(root, parser, sql_name)
    duplicates = Counter(key for _, _, key in units)
    builder = ChunkBuilder(
        Chunking(**payload["settings"]), branch=payload["branch"], groups=payload["groups"]
    )
    repo, path, sha = payload["repo"], payload["path"], payload["sha"]
    chunks, edges = [], {}

    def rule(node):
        return parser.ruleNames[node.getRuleIndex()]

    def span(ctx):
        start, end = ctx.start.start, ctx.stop.stop + 1
        tail = re.match(r"[ \t\r\n]*;", text[end:])
        return start, end + len(tail[0]) if tail else end

    def canonical(value):
        lex = PlSqlLexer(InputStream(value))
        lex.removeErrorListeners()
        lex.addErrorListener(QuietErrors())
        comments = {
            PlSqlLexer.SINGLE_LINE_COMMENT,
            PlSqlLexer.MULTI_LINE_COMMENT,
            PlSqlLexer.REMARK_COMMENT,
        }
        return "\x1f".join(
            " ".join(token.text.split()) if token.type in comments else token.text
            for token in lex.getAllTokens()
            if token.type != PlSqlLexer.SPACES
        )

    def emit(ctx, kind, key, content, part=1):
        start, end = span(ctx)
        return builder.make(
            repo,
            path,
            sha,
            nkey=key,
            kind=kind,
            content=content,
            start_line=text.count("\n", 0, start) + 1,
            end_line=text.count("\n", 0, end - 1) + 1,
            part=part,
            source_type="plsql",
            language="PL/SQL",
            canonical=canonical(content),
        )

    def edge(source, rel, target):
        record = Edge(src_key=source, rel=rel, dst_key=target, repo=repo, path=path)
        edges[source, rel, target] = record

    identified = []
    for ctx, kind, key in units:
        base = key
        if duplicates[key] > 1:
            parameters = getattr(ctx, "parameter", lambda: [])()
            types = [
                sql_name(p.type_spec().getText()) if p.type_spec() else "?" for p in parameters
            ]
            key += "(" + ",".join(types) + ")"
        identified.append((ctx, kind, key, base))
    known = {
        key.removeprefix("plsql:")
        for _, kind, key, _ in identified
        if kind in {"procedure", "function"}
    }

    def owned_walk(ctx):
        stack = [ctx]
        while stack:
            node = stack.pop()
            if not hasattr(node, "getRuleIndex"):
                continue
            yield node
            stack.extend(
                child
                for child in reversed(getattr(node, "children", None) or [])
                if not hasattr(child, "getRuleIndex") or rule(child) not in ROUTINES
            )

    def table_edge(key, rel, target):
        value = sql_name(target.getText())
        if "@" not in value:
            edge(key, rel, "table:" + (value if len(name_parts(value)) > 1 else "PUBLIC." + value))

    def resolve_call(value, owner):
        value = sql_name(value)
        if len(name_parts(value)) > 1:
            return value if value in known else None
        scope = name_parts(owner.removeprefix("plsql:"))
        while True:
            candidate = ".".join([*scope, value])
            if candidate in known:
                return candidate
            if not scope:
                return None
            scope.pop()

    for ctx, kind, key, base in identified:
        start, end = span(ctx)
        content = text[start:end].strip()
        try:
            chunks.append(emit(ctx, kind, key, content))
        except OversizeUnitError:
            body = getattr(ctx, "body", lambda: None)()
            sequence = body.seq_of_statements() if body is not None else None
            statements = sequence.statement() if sequence is not None else []
            if not statements:
                raise
            cursor = body.BEGIN().getSymbol().stop + 1
            prefix = text[start:cursor] + "\n"
            suffix = "\n" + text[span(statements[-1])[1] : end]
            groups, current = [], []
            for statement in statements:
                _, b = span(statement)
                item = text[cursor:b].strip()
                cursor = b
                try:
                    candidate = emit(ctx, kind, key, prefix + "\n".join([*current, item]) + suffix)
                    split = token_count(candidate.embed_text) > builder.settings.target_max
                except OversizeUnitError:
                    if not current:
                        raise
                    split = True
                if current and split:
                    groups.append(current)
                    current = []
                current.append(item)
            if current:
                groups.append(current)
            chunks.extend(
                emit(ctx, kind, key, prefix + "\n".join(group) + suffix, part)
                for part, group in enumerate(groups, 1)
            )
        aliases = {
            sql_name(n.query_name().getText())
            for n in owned_walk(ctx)
            if rule(n) == "subquery_factoring_clause" and n.query_name() is not None
        }
        for node in owned_walk(ctx):
            name = rule(node)
            if name in {"update_statement", "delete_statement", "insert_into_clause"}:
                target = next((n for n in walk(node) if rule(n) == "tableview_name"), None)
                if target is not None:
                    table_edge(key, "writes", target)
            elif name == "merge_statement":
                targets = node.selected_tableview()
                if targets[0].tableview_name() is not None:
                    table_edge(key, "writes", targets[0].tableview_name())
                if targets[1].tableview_name() is not None:
                    table_edge(key, "reads", targets[1].tableview_name())
            elif name == "tableview_name":
                ancestors, parent = [], node.parentCtx
                while parent is not None and parent is not ctx:
                    ancestors.append(rule(parent))
                    parent = parent.parentCtx
                value = sql_name(node.getText())
                if "from_clause" in ancestors and value not in aliases:
                    table_edge(key, "reads", node)
            elif name == "call_statement":
                routines = node.routine_name()
                # Multiple routine contexts describe object/member chains, not
                # an unambiguous standalone routine call.
                if len(routines) == 1:
                    target = resolve_call(routines[0].getText(), base)
                    if target is not None:
                        edge(key, "calls", "plsql:" + target)
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise ValueError("Ambiguous PL/SQL routine identities")
    return {
        "chunks": [c.model_dump(mode="json") for c in chunks],
        "edges": [e.model_dump() for e in edges.values()],
    }


def main():
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
        resource.setrlimit(resource.RLIMIT_AS, (1_500_000_000, 1_500_000_000))
    except ImportError:
        pass
    try:
        raw = sys.stdin.buffer.read(2_100_001)
        if len(raw) > 2_100_000:
            raise ValueError("Input limit")
        result = parse(json.loads(raw))
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

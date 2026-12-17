"""Static SQLite declarations in standalone Python literals; never execute SQL.

Keys identify declarations in their lexical Python owner, not a proven runtime database.
Only files explicitly importing sqlite3 and unescaped, non-interpolated literals qualify.
"""

import ast
import logging
import re
from collections import Counter, defaultdict

from sqlglot import exp
from sqlglot.dialects.sqlite import SQLite
from sqlglot.errors import ErrorLevel, ParseError, TokenError
from sqlglot.tokens import TokenType

from kb.models import Edge
from kb.parse.ddl import table_key

LOG = logging.getLogger(__name__)


class _SQLiteParser(SQLite.Parser):
    def _warn_unsupported(self):
        # SQLGlot's normal generic-command fallback warning contains source text.
        raise ValueError("Embedded SQLite declaration syntax is unsupported")


def extract_sqlite(builder, repo, path, text, sha, tree, records, module):
    coverage = Counter()
    has_sqlite = any(
        isinstance(n, ast.Import)
        and any(a.name == "sqlite3" for a in n.names)
        or isinstance(n, ast.ImportFrom)
        and n.module == "sqlite3"
        for n in ast.walk(tree)
    )
    if not has_sqlite:
        return [], [], coverage
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    tables = defaultdict(list)
    references = defaultdict(set)
    dialect = SQLite()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        parent = parents.get(node)
        if not (
            isinstance(parent, (ast.Assign, ast.AnnAssign))
            and parent.value is node
            or isinstance(parent, ast.Call)
            and (node in parent.args or any(k.value is node for k in parent.keywords))
        ):
            continue
        value = node.value
        if not re.search(r"(?i)\bCREATE\s+(?:(?:TEMP|TEMPORARY|VIRTUAL)\s+)?TABLE\b", value):
            continue
        coverage["candidate_literals"] += 1
        raw = ast.get_source_segment(text, node)
        match = re.match("(?i)(?:r|u)?(\"\"\"|'''|\"|')", raw or "")
        if not match or raw[match.end() : -len(match[1])] != value:
            coverage["unmapped_literals"] += 1
            continue
        owner_node = parent
        owners = {n: name for n, name, _ in records}
        while owner_node is not None and owner_node not in owners:
            owner_node = parents.get(owner_node)
        owner = module + ("." + owners[owner_node] if owner_node in owners else "")
        base_line = node.lineno + raw[: match.end()].count("\n")
        try:
            tokens = dialect.tokenizer().tokenize(value)
        except TokenError:
            coverage["unsupported_statements"] += 1
            continue
        bounds, start, lexical = [], 0, []
        for token in tokens:
            lexical.append(token)
            if token.token_type == TokenType.SEMICOLON:
                bounds.append((start, token.end + 1, lexical))
                start, lexical = token.end + 1, []
        if lexical:
            bounds.append((start, len(value), lexical))
        for start, end, lexical in bounds:
            words = [t.text.upper() for t in lexical]
            if not words or words[0] != "CREATE":
                continue
            index = 1
            while index < len(words) and words[index] in {"TEMP", "TEMPORARY"}:
                index += 1
            if index >= len(words) or words[index] != "TABLE":
                coverage["unsupported_statements"] += 1
                coverage[
                    "virtual_table_statements"
                    if "VIRTUAL" in words[:3]
                    else "other_create_statements"
                ] += 1
                continue
            try:
                parsed = [
                    p
                    for p in _SQLiteParser(
                        dialect=dialect, error_level=ErrorLevel.RAISE, error_message_context=0
                    ).parse(lexical, sql=value)
                    if p is not None
                ]
                statement = parsed[0] if len(parsed) == 1 else None
                if not isinstance(statement, exp.Create) or statement.args.get("kind") != "TABLE":
                    raise ValueError("Embedded SQLite declaration syntax is unsupported")
                target = (
                    statement.this.this
                    if isinstance(statement.this, exp.Schema)
                    else statement.this
                )
                if not isinstance(target, exp.Table):
                    raise ValueError("Embedded SQLite declaration has no static table")
                key = owner, table_key(target)
                fragment = value[start:end]
                start += len(fragment) - len(fragment.lstrip())
                tables[key].append(
                    (
                        value[start:end].strip(),
                        statement.sql(dialect="sqlite"),
                        base_line + value.count("\n", 0, start),
                        base_line + value.count("\n", 0, end - 1),
                    )
                )
                for reference in statement.find_all(exp.Reference):
                    target = reference.find(exp.Table)
                    if target is not None:
                        references[key].add((owner, table_key(target)))
                coverage["table_statements"] += 1
            except (ParseError, TokenError, ValueError):
                coverage["unsupported_statements"] += 1
    chunks, edges = [], []

    def natural(key):
        return f"py-sql:{key[0]}#{key[1]}"

    for key, units in sorted(tables.items()):
        units.sort(key=lambda record: record[2])
        chunks.append(
            builder.make(
                repo,
                path,
                sha,
                nkey=natural(key),
                kind="embedded_table",
                content="\n\n".join(u[0] for u in units),
                canonical="\n".join(u[1] for u in units),
                start_line=min(u[2] for u in units),
                end_line=max(u[3] for u in units),
                parent_id=builder.identity(repo, path, "py:" + key[0]),
                source_type="db",
                language="SQLite",
            )
        )
        for target in sorted(references[key]):
            if target in tables:
                edges.append(
                    Edge(
                        src_key=natural(key),
                        rel="references",
                        dst_key=natural(target),
                        repo=repo,
                        path=path,
                    )
                )
    if coverage["unsupported_statements"] or coverage["unmapped_literals"]:
        LOG.warning("Skipped unsupported or unmapped embedded SQLite declarations in %s", path)
    return chunks, edges, coverage

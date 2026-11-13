"""SQLGlot table units with original source and per-table indexes/foreign keys."""

from collections import defaultdict

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError
from sqlglot.tokens import Tokenizer, TokenType

from kb.models import Edge
from kb.parse.common import ChunkBuilder, excluded


def table_key(table):
    def name(identifier, default):
        if identifier is None:
            return default
        value = identifier.name
        return value if identifier.args.get("quoted") else value.upper()

    return "table:" + name(table.args.get("db"), "PUBLIC") + "." + name(table.this, "")


class DDLChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)

    def matches(self, path):
        return path.lower().endswith(".sql") and not excluded(path)

    def parse(self, repo, path, text, sha):
        if not self.matches(path) or excluded(path, text):
            return [], []
        # Lexer offsets retain comments/literal semicolons while locating terminators.
        bounds, start, statement_tokens = [], 0, []
        for token in Tokenizer().tokenize(text):
            statement_tokens.append(token)
            if token.token_type == TokenType.SEMICOLON:
                bounds.append((start, token.end + 1, statement_tokens))
                statement_tokens = []
                start = token.end + 1
        if text[start:].strip():
            bounds.append((start, len(text), statement_tokens))
        tables, indexes, edges = {}, defaultdict(list), []
        for start, end, lexical in bounds:
            words = [token.text.upper() for token in lexical]
            if not words or words[0] not in {"CREATE", "ALTER", "COMMENT"}:
                continue
            kind_index = 1
            while kind_index < len(words) and words[kind_index] in {
                "OR",
                "REPLACE",
                "GLOBAL",
                "LOCAL",
                "TEMP",
                "TEMPORARY",
                "UNLOGGED",
                "UNIQUE",
                "ON",
            }:
                kind_index += 1
            if kind_index >= len(words) or words[kind_index] not in {"TABLE", "INDEX", "COLUMN"}:
                continue
            fragment = text[start:end]
            leading = len(fragment) - len(fragment.lstrip())
            start += leading
            content = fragment.strip()
            if not content:
                continue
            try:
                parsed = sqlglot.parse_one(content)
            except ParseError:
                raise ValueError("SQL DDL parsing failed") from None
            if not isinstance(parsed, (exp.Create, exp.Alter, exp.Comment)):
                continue
            kind = (parsed.args.get("kind") or "").upper()
            if kind not in {"TABLE", "INDEX", "COLUMN"}:
                continue
            table = parsed.find(exp.Table)
            if (
                table is None
                and isinstance(parsed, exp.Comment)
                and isinstance(parsed.this, exp.Column)
            ):
                column = parsed.this
                table = exp.Table(this=column.args.get("table"), db=column.args.get("db"))
            if table is None:
                raise ValueError("SQL declaration has no resolvable table")
            key = table_key(table)
            record = (start, end, content, parsed.sql())
            if kind == "INDEX" or isinstance(parsed, (exp.Alter, exp.Comment)):
                indexes[key].append(record)
            else:
                if key in tables:
                    raise ValueError("Duplicate table declarations in one file")
                tables[key] = [record]
            for foreign in parsed.find_all(exp.ForeignKey):
                reference = foreign.args.get("reference")
                target = reference.find(exp.Table) if reference is not None else None
                if target is not None:
                    edges.append(
                        Edge(
                            src_key=key,
                            rel="references",
                            dst_key=table_key(target),
                            repo=repo,
                            path=path,
                        )
                    )
        for key in indexes:
            if key not in tables:
                tables[key] = []
        chunks = []
        for key, records in tables.items():
            records.extend(indexes[key])
            records.sort()
            chunks.append(
                self.builder.make(
                    repo,
                    path,
                    sha,
                    nkey=key,
                    kind="table",
                    content="\n\n".join(record[2] for record in records),
                    canonical="\n".join(record[3] for record in records),
                    start_line=text.count("\n", 0, records[0][0]) + 1,
                    end_line=text.count("\n", 0, max(record[1] for record in records) - 1) + 1,
                    source_type="db",
                    language="SQL",
                )
            )
        return chunks, edges

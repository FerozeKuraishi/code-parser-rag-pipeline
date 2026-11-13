"""Markdown block sections; local-worker outline corrected against real token maps."""

import json
import re
from collections import Counter

from markdown_it import MarkdownIt

from kb.models import Edge
from kb.parse.common import ChunkBuilder, excluded
from kb.tokens import token_count


class MarkdownChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None, known_keys=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)
        self.md = MarkdownIt("commonmark").enable("table")
        self.known_keys = set(known_keys or [])

    def matches(self, path):
        return path.lower().endswith((".md", ".markdown")) and not excluded(path)

    def _canonical(self, content):
        units = []
        for token in self.md.parse(content):
            if token.nesting:
                units.append((token.type, token.tag, token.attrs))
            if token.type in {"fence", "code_block", "html_block"}:
                units.append((token.type, token.info, token.content))
            elif token.type == "inline":
                units.extend(
                    (
                        child.type,
                        child.attrs,
                        child.content
                        if child.type in {"code_inline", "html_inline"}
                        else " ".join(child.content.split()),
                    )
                    for child in token.children or []
                )
        return json.dumps(units, ensure_ascii=False)

    def parse(self, repo, path, text, sha):
        if not self.matches(path) or excluded(path, text):
            return [], []
        tokens, lines = self.md.parse(text), text.splitlines()
        stack, headings = [], []
        for index, token in enumerate(tokens):
            if token.type == "heading_open":
                level = int(token.tag[1:])
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, tokens[index + 1].content))
                headings.append((token.map[0], "/".join(title for _, title in stack)))
        if not headings or headings[0][0] > 0:
            headings.insert(0, (0, "Overview"))
        chunks, edges, parts = [], [], Counter()
        for index, (start, heading) in enumerate(headings):
            end = headings[index + 1][0] if index + 1 < len(headings) else len(lines)
            if not "\n".join(lines[start:end]).strip():
                continue
            blocks = sorted(
                {tuple(t.map) for t in tokens if t.level == 0 and t.map and start <= t.map[0] < end}
            )
            if not blocks:
                blocks = [(start, end)]
            groups, begin, finish = [], blocks[0][0], blocks[0][1]
            target = min(600, self.builder.settings.target_max)
            for block_start, block_end in blocks[1:]:
                if token_count("\n".join(lines[begin:block_end])) > target:
                    groups.append((begin, finish))
                    begin = block_start
                finish = block_end
            groups.append((begin, finish))
            nkey = f"doc:{repo}:{path}#{heading}"
            for begin, finish in groups:
                parts[nkey] += 1
                content = "\n".join(lines[begin:finish]).strip()
                chunk = self.builder.make(
                    repo,
                    path,
                    sha,
                    nkey=nkey,
                    kind="section",
                    content=content,
                    start_line=begin + 1,
                    end_line=finish,
                    source_type="doc",
                    language="Markdown",
                    part=parts[nkey],
                    canonical=self._canonical(content),
                )
                chunks.append(chunk)
                for key in sorted(self.known_keys):
                    if re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", content):
                        edges.append(
                            Edge(src_key=nkey, rel="mentions", dst_key=key, repo=repo, path=path)
                        )
        return chunks, edges

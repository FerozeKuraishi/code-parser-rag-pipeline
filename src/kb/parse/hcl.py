"""Whole Terraform blocks with structural references and literal-safe hashes."""

import logging
from collections import OrderedDict
from pathlib import PurePosixPath

from tree_sitter_language_pack import get_parser

from kb.models import Edge
from kb.parse.common import ChunkBuilder, canonical_source, excluded
from kb.parse.java import OversizeUnitError

LOG = logging.getLogger(__name__)
IGNORED = {"var", "local", "each", "count", "self", "path", "terraform"}


def walk(node):
    yield node
    for child in node.named_children:
        yield from walk(child)


def canonical(node, data):
    # Heredoc contents are literals too: generic whitespace lexing loses meaning.
    if node.type in {"string_lit", "heredoc_template", "quoted_template"}:
        return data[node.start_byte : node.end_byte].decode("utf-8")
    if not node.children:
        return canonical_source(data[node.start_byte : node.end_byte].decode("utf-8"))
    return "\x1f".join(canonical(child, data) for child in node.children)


def references(block):
    for node in walk(block):
        if node.type != "variable_expr" or node.has_error:
            continue
        prefix = node.text.decode("utf-8")
        if prefix in IGNORED:
            continue
        siblings = node.parent.named_children
        attrs = []
        for sibling in siblings[siblings.index(node) + 1 :]:
            if sibling.type != "get_attr":
                break
            attrs.append(sibling.named_children[0].text.decode("utf-8"))
        count = 2 if prefix == "data" else 1
        if len(attrs) >= count:
            yield ".".join([prefix, *attrs[:count]])


class TerraformChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)
        self.parser = get_parser("hcl")

    def matches(self, path):
        return path.endswith(".tf") and not excluded(path)

    def parse(self, repo, path, text, sha):
        if not self.matches(path) or excluded(path, text):
            return [], []
        data = text.encode("utf-8")
        root = self.parser.parse(data).root_node
        module = PurePosixPath(path).parent.as_posix()
        nodes = [
            child
            for node in root.named_children
            for child in (node.named_children if node.type == "body" else [node])
            if child.type not in {"comment", "line_comment", "block_comment"}
        ]
        units = OrderedDict()
        if root.has_error:
            # Be conservative even below the spec's 20% threshold: invalid syntax
            # supplies citation-bearing top-level source, never semantic guesses.
            LOG.warning("HCL parse fallback: %s", path)
            for index, node in enumerate(nodes, 1):
                units[f"fallback.{index}"] = ("parse_fallback", [node])
        else:
            for block in nodes:
                if block.type != "block":
                    continue
                kind = block.named_children[0].text.decode("utf-8")
                labels = [
                    child.text.decode("utf-8")[1:-1]
                    for child in block.named_children
                    if child.type == "string_lit"
                ]
                if kind in {"resource", "data"} and len(labels) == 2:
                    key = ".".join(labels)
                    if kind == "data":
                        key = "data." + key
                elif kind == "module" and len(labels) == 1:
                    key = "module." + labels[0]
                elif kind in {"variable", "output"} and len(labels) == 1:
                    key = kind + "s"
                    kind = key
                else:
                    continue
                units.setdefault(key, (kind, []))[1].append(block)
        chunks, edges = [], {}
        for key, (kind, blocks) in units.items():
            nkey = f"tf:{module}:{key}"

            def make(group, part, nkey=nkey, kind=kind):
                return self.builder.make(
                    repo,
                    path,
                    sha,
                    nkey=nkey,
                    kind=kind,
                    part=part,
                    content="\n".join(
                        data[b.start_byte : b.end_byte].decode("utf-8") for b in group
                    ),
                    start_line=group[0].start_point.row + 1,
                    end_line=group[-1].end_point.row + int(group[-1].end_point.column > 0),
                    source_type="iac",
                    language="HCL",
                    canonical="\x1f".join(canonical(block, data) for block in group),
                )

            group, part = [], 1
            for block in blocks:
                try:
                    candidate = make([*group, block], part)
                except OversizeUnitError:
                    if not group:
                        raise
                    chunks.append(make(group, part))
                    part += 1
                    group = [block]
                    candidate = make(group, part)  # Atomic blocks still fail loudly.
                else:
                    group.append(block)
            chunks.append(candidate)
            if not root.has_error:
                for block in blocks:
                    for target in references(block):
                        dst = f"tf:{module}:{target}"
                        if dst != nkey:
                            edge = Edge(
                                src_key=nkey, rel="depends_on", dst_key=dst, repo=repo, path=path
                            )
                            edges[(nkey, "depends_on", dst, repo, path)] = edge
        return chunks, [edges[key] for key in sorted(edges)]

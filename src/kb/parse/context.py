"""Reviewed business context from the kb-context repo: one layer 4 item per rule file.

Only the branch registered for the repo (main) is ever ingested, so a rule becomes verified by
being merged. Status is not taken from the file: ingest derives it from citation hashes.
"""

import re

import yaml

from kb.models import Edge
from kb.parse.common import ChunkBuilder

ITEM_PATH = re.compile(
    r"(?:^|/)domains/([A-Za-z0-9_.-]{1,200})/business-rules/([A-Za-z0-9][A-Za-z0-9_.-]{0,150})\.md$"
)
CITE = re.compile(r"(?P<key>[a-z]+:[^\s@]{1,1000})(?:@(?P<commit>[0-9a-f]{7,40}))?")
ITEM_ID = re.compile(r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-[0-9]{3,}")


def front_matter(text):
    """(metadata, first body line number) for a `---` delimited YAML header."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Context item needs a YAML front matter header")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise ValueError("Context item front matter is not closed") from None
    try:
        meta = yaml.safe_load("\n".join(lines[1:end]))
    except yaml.YAMLError:
        raise ValueError("Context item front matter is not valid YAML") from None
    if not isinstance(meta, dict):
        raise ValueError("Context item front matter must be a mapping")
    return meta, end + 2


def parse_cites(meta):
    """[(nkey, commit or None)] from `cites`, each `nkey` or `nkey@commit`."""
    cites = meta.get("cites")
    if not isinstance(cites, list) or not cites or len(cites) > 50:
        raise ValueError("Context item needs 1-50 cites")
    parsed = []
    for cite in cites:
        match = CITE.fullmatch(cite) if isinstance(cite, str) else None
        if match is None:
            raise ValueError("Context item cite must be a natural key, optionally @commit")
        parsed.append((match["key"], match["commit"]))
    return parsed


class ContextChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)

    def matches(self, path):
        return ITEM_PATH.search(path) is not None

    def parse(self, repo, path, text, sha):
        match = ITEM_PATH.search(path)
        if match is None:
            return [], []
        domain = match[1]
        meta, _ = front_matter(text)
        item = meta.get("id")
        if not isinstance(item, str) or not ITEM_ID.fullmatch(item):
            raise ValueError("Context item id must look like BR-DOMAIN-001")
        if meta.get("type") != "business_rule" or meta.get("domain") != domain:
            raise ValueError("Context item type and domain must match its path")
        cites = parse_cites(meta)
        lines = text.splitlines()
        nkey = f"context:{domain}:{item}"
        chunk = self.builder.make(
            repo,
            path,
            sha,
            nkey=nkey,
            kind="business_rule",
            content=text.strip(),
            start_line=1,
            end_line=max(1, len(lines)),
            source_type="context",
            language="Markdown",
        )
        provenance = {
            key: meta[key] if isinstance(meta.get(key), str) else None
            for key in ("generator_model", "prompt_version")
        }
        chunk = chunk.model_copy(update={"layer": 4, "domain": domain, **provenance})
        edges = [
            Edge(src_key=nkey, rel="cites", dst_key=key, repo=repo, path=path)
            for key in sorted({key for key, _ in cites})
        ]
        return [chunk], edges

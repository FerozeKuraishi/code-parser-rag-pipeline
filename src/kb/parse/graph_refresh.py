"""Select unchanged files whose derived links change when other files change."""

from kb.models import Chunk
from kb.parse.doc_mentions import MentionIndex
from kb.parse.java_links import extract_edges


def extra_graph_paths(
    repo: str, documents: dict[str, str], before: list[Chunk], after: list[Chunk], changed: set[str]
) -> set[str]:
    def fingerprint(chunks):
        return {
            (c.source_type, c.artifact_kind, c.nkey)
            for c in chunks
            if c.nkey.startswith("java:") or c.source_type == "config"
        }

    old = [c for c in before if c.repo == repo and c.layer == 1]
    new = [c for c in after if c.repo == repo and c.layer == 1]

    old_keys = {c.nkey for c in old}
    new_keys = {c.nkey for c in new}
    delta = old_keys ^ new_keys

    result: set[str] = set()

    if delta:
        index = MentionIndex(delta)
        for c in new:
            if c.source_type == "doc" and c.path in documents and c.path not in changed:
                if index.find_in(c.content, self_key=c.nkey):
                    result.add(c.path)

    if fingerprint(old) != fingerprint(new):
        candidates = {c.path for c in new if c.path in documents and c.path not in changed}
        for path in sorted(p for p in candidates if p.endswith(".java")):
            before_edges = {
                (e.src_key, e.rel, e.dst_key)
                for e in extract_edges(repo, path, documents[path], old)
            }
            after_edges = {
                (e.src_key, e.rel, e.dst_key)
                for e in extract_edges(repo, path, documents[path], new)
            }
            if before_edges != after_edges:
                result.add(path)

    return result

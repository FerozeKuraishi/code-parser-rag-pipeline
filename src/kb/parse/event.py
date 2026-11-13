"""JSON/Avro event schemas. Local-worker implementation with reviewed path/line guards."""

import json
from pathlib import PurePosixPath

import yaml

from kb.models import Edge
from kb.parse.common import ChunkBuilder, excluded


class EventChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)

    def matches(self, path):
        return path.lower().endswith((".avsc", ".schema.json")) and not excluded(path)

    def parse(self, repo, path, text, sha):
        if not self.matches(path) or excluded(path, text):
            return [], []
        try:
            doc = json.loads(text)
        except ValueError:
            raise ValueError("Invalid event schema JSON") from None
        if not isinstance(doc, dict):
            raise ValueError("Event schema must be an object")
        namespace = doc.get("namespace", "")
        name = doc.get("name") or doc.get("title") or PurePosixPath(path).stem
        if not isinstance(name, str) or not isinstance(namespace, str):
            raise ValueError("Event schema needs a string name and namespace")
        eventname = f"{namespace}.{name}" if namespace else name
        lines = text.splitlines()
        nonblank = [i for i, line in enumerate(lines) if line.strip()]
        chunk = self.builder.make(
            repo,
            path,
            sha,
            nkey="event:" + eventname,
            kind="event_schema",
            content=text.strip(),
            start_line=nonblank[0] + 1,
            end_line=nonblank[-1] + 1,
            source_type="event",
            language="JSON",
            canonical=json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
        )
        return [chunk], []

    def parse_topics(self, repo, path, text, sha):
        doc = yaml.safe_load(text)
        topics = doc.get("topics", {}) if isinstance(doc, dict) else {}
        if not isinstance(topics, dict):
            raise ValueError("Topic mapping must contain an object")
        chunks, edges = [], []
        for name, details in sorted(topics.items()):
            if not isinstance(name, str) or not isinstance(details, dict):
                raise ValueError("Invalid topic card")
            content = yaml.safe_dump({name: details}, sort_keys=True)
            key = "topic:" + name
            chunks.append(
                self.builder.make(
                    repo,
                    path,
                    sha,
                    nkey=key,
                    kind="topic_card",
                    content=content,
                    start_line=1,
                    end_line=max(1, len(text.splitlines())),
                    source_type="event",
                    language="YAML",
                    canonical=content,
                )
            )
            schema = details.get("schema")
            if isinstance(schema, str):
                target = schema if schema.startswith("event:") else "event:" + schema
                edges.append(
                    Edge(src_key=target, rel="schema_of", dst_key=key, repo=repo, path=path)
                )
        return chunks, edges

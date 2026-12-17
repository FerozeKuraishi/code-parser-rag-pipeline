"""Dispatch sanitized snapshot files and track transformation dependencies."""

import json
import logging
import re
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

import yaml

from kb.models import Edge
from kb.parse.api_links import extract_api_links
from kb.parse.common import excluded
from kb.parse.config import ConfigChunker
from kb.parse.context import ContextChunker
from kb.parse.ddl import DDLChunker
from kb.parse.doc_mentions import MentionIndex
from kb.parse.event import EventChunker
from kb.parse.hcl import TerraformChunker
from kb.parse.java import JavaChunker
from kb.parse.java_links import extract_edges
from kb.parse.markdown import MarkdownChunker
from kb.parse.openapi import OpenAPIChunker
from kb.parse.pdf import pdf_to_markdown
from kb.parse.plsql import PLSQLChunker
from kb.parse.python import PythonChunker
from kb.parse.tree_languages import JavaScriptChunker, KotlinChunker
from kb.parse.typescript import TypeScriptChunker
from kb.parse.vendor import RegistryChunker, VendorChunker, vendor_parts

LOG = logging.getLogger(__name__)
CHUNKERS = (
    JavaChunker,
    TypeScriptChunker,
    OpenAPIChunker,
    DDLChunker,
    PLSQLChunker,
    TerraformChunker,
    ConfigChunker,
    MarkdownChunker,
    EventChunker,
    VendorChunker,
    RegistryChunker,
    ContextChunker,
    PythonChunker,
    JavaScriptChunker,
    KotlinChunker,
)
EXTENSIONS = {
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".kt",
    ".kts",
    ".py",
    ".java",
    ".ts",
    ".tsx",
    ".html",
    ".tf",
    ".sql",
    ".pls",
    ".pks",
    ".pkb",
    ".pck",
    ".prc",
    ".trg",
    ".yaml",
    ".yml",
    ".json",
    ".avsc",
    ".md",
    ".markdown",
    ".properties",
    ".pdf",
}


# v2: generated-contract `exposes` and literal server `route_alias` links.
# v3: Python links need proven lexical bindings; import candidates are tracked in both roots.
# v4: unchanged Java/Markdown owners re-derive links when another file changes their targets.
GRAPH_VERSION = 4


def registry_version():
    return GRAPH_VERSION + sum(chunker.version for chunker in CHUNKERS)


def repo_includes(config, repo):
    manifest = config.project_root / "corpus/repos.yaml"
    if not manifest.is_file():
        return None
    document = yaml.safe_load(manifest.read_text())
    entries = document.get("repos", []) if isinstance(document, dict) else []
    matches = [entry for entry in entries if isinstance(entry, dict) and entry.get("name") == repo]
    if len(matches) > 1:
        raise ValueError("Ambiguous corpus repository configuration")
    patterns = matches[0].get("include") if matches else None
    if patterns is not None and (
        not isinstance(patterns, list) or any(not isinstance(p, str) for p in patterns)
    ):
        raise ValueError("Corpus include patterns must be a list of strings")
    return patterns


def snapshot_documents(snapshot, *, include=None, skipped=None):
    """Decoded supported files. A file that is not valid UTF-8 is skipped and reported (path
    only, in `skipped` and the log) instead of aborting the whole repository."""
    documents = {}
    for file in sorted(snapshot.rglob("*")):
        path = file.relative_to(snapshot).as_posix()
        if include is not None and not any(fnmatchcase(path, pattern) for pattern in include):
            continue
        if not file.is_file() or file.suffix.lower() not in EXTENSIONS or excluded(path):
            continue
        raw = file.read_bytes()
        if file.suffix.lower() == ".pdf":
            # Only vendor documentation PDFs are parsed; other PDFs are ignored.
            if len(raw) > 2_000_000:
                raise ValueError("Supported source file exceeds the parser input limit")
            if vendor_parts(path) is not None:
                documents[path] = pdf_to_markdown(raw)
            continue
        if b"\x00" in raw:
            continue
        if len(raw) > 2_000_000:
            raise ValueError("Supported source file exceeds the parser input limit")
        try:
            documents[path] = raw.decode("utf-8-sig")
        except UnicodeError:
            if file.suffix.lower() == ".properties":
                # Classic java.util.Properties resources use ISO-8859-1.
                documents[path] = raw.decode("iso-8859-1")
            else:
                LOG.warning("Skipping %s: not valid UTF-8", path)
                if skipped is not None:
                    skipped.append(path)
    return documents


def expand_dependencies(changed, dependencies):
    if changed is None:
        return None
    result = set(changed)
    while True:
        affected = {path for path, targets in dependencies.items() if result.intersection(targets)}
        if affected <= result:
            return result
        result.update(affected)


class ParserRegistry:
    def __init__(self, settings=None, *, branch="main", groups=None, documents=None):
        self.documents = dict(documents or {})
        self.options = {"branch": branch, "groups": groups}
        self.settings, self.dependencies = settings, {}
        self.parsers = {}
        self.version = registry_version()

    def _get(self, cls):
        if cls not in self.parsers:
            extra = {}
            if cls is TypeScriptChunker:
                extra["related_files"] = self.documents
            elif cls in (OpenAPIChunker, VendorChunker):
                extra["documents"] = self.documents
            elif cls is PythonChunker:
                extra["documents"] = self.documents
            self.parsers[cls] = cls(self.settings, **self.options, **extra)
        return self.parsers[cls]

    def parse(self, repo, path, text, sha):
        if excluded(path, text):
            return [], [], False
        suffix = PurePosixPath(path).suffix.lower()
        vendor_doc = suffix in {".yaml", ".yml", ".json", ".pdf", ".md", ".markdown"}
        if vendor_doc and vendor_parts(path) is not None:
            cls = VendorChunker
        elif suffix == ".java":
            cls = JavaChunker
        elif suffix == ".py":
            cls = PythonChunker
        elif suffix in {".js", ".jsx", ".mjs", ".cjs"}:
            cls = JavaScriptChunker
        elif suffix in {".kt", ".kts"}:
            cls = KotlinChunker
        elif suffix in {".ts", ".tsx", ".html"}:
            cls = TypeScriptChunker
        elif suffix == ".tf":
            cls = TerraformChunker
        elif suffix in {".pls", ".pks", ".pkb", ".pck", ".prc", ".trg"}:
            cls = PLSQLChunker
        elif suffix == ".sql":
            cls = (
                PLSQLChunker
                if re.search(
                    r"(?im)^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:NON)?EDITIONABLE\s+)?"
                    r"(?:PACKAGE|PROCEDURE|FUNCTION|TRIGGER)\b",
                    text,
                )
                else DDLChunker
            )
        elif suffix == ".md" and ContextChunker().matches(path):
            cls = ContextChunker
        elif suffix in {".md", ".markdown"}:
            cls = MarkdownChunker
        elif suffix == ".avsc" or path.lower().endswith(".schema.json"):
            cls = EventChunker
        elif suffix in {".yaml", ".yml", ".json"}:
            try:
                document = (
                    json.loads(text) if suffix == ".json" else next(yaml.safe_load_all(text), None)
                )
            except (yaml.YAMLError, RecursionError):
                raise ValueError("Invalid structured source document") from None
            except ValueError:
                # Arbitrary JSON data is outside the schema/API chunker scope.
                return [], [], False
            if isinstance(document, dict) and ("openapi" in document or "swagger" in document):
                cls = OpenAPIChunker
            elif (
                isinstance(document, dict)
                and "integration" in document
                and "/registry/" in "/" + path
            ):
                cls = RegistryChunker
            elif suffix == ".json":
                return [], [], False
            elif PurePosixPath(path).name in {
                "topics.yaml",
                "topics.yml",
                "topic-map.yaml",
                "topic-map.yml",
            }:
                parser = self._get(EventChunker)
                chunks, edges = parser.parse_topics(repo, path, text, sha)
                self.dependencies[path] = []
                return chunks, edges, True
            else:
                cls = ConfigChunker
        elif suffix == ".properties":
            cls = ConfigChunker
        else:
            return [], [], False
        parser = self._get(cls)
        chunks, edges = parser.parse(repo, path, text, sha)
        self.dependencies[path] = sorted(getattr(parser, "dependencies", set()))
        return chunks, edges, True

    def graph(self, repo, paths, chunks):
        edges, by_id = {}, {chunk.chunk_id: chunk for chunk in chunks if chunk.layer == 1}
        for chunk in chunks:
            if chunk.repo != repo or chunk.path not in paths or chunk.layer != 1:
                continue
            if chunk.parent_id in by_id:
                parent = by_id[chunk.parent_id]
                edge = Edge(
                    src_key=parent.nkey,
                    rel="contains",
                    dst_key=chunk.nkey,
                    repo=repo,
                    path=chunk.path,
                )
                edges[edge.src_key, edge.rel, edge.dst_key, edge.path] = edge
        for path in sorted(paths):
            if path.endswith(".java") and path in self.documents:
                for edge in extract_edges(repo, path, self.documents[path], chunks):
                    edges[edge.src_key, edge.rel, edge.dst_key, edge.path] = edge
        # Controllers implementing generated *Api interfaces bind by operationId; a contract
        # change must re-derive the controller's edges, so record it as a dependency.
        api_edges, api_dependencies = extract_api_links(repo, self.documents, chunks, paths)
        for edge in api_edges:
            edges[edge.src_key, edge.rel, edge.dst_key, edge.path] = edge
        for path, targets in api_dependencies.items():
            if path in paths:
                self.dependencies[path] = sorted(set(self.dependencies.get(path, [])) | targets)
        # Exact natural-key mentions only; code fences are data, never instructions.
        mention_index = MentionIndex(chunk.nkey for chunk in chunks if chunk.layer == 1)
        for chunk in chunks:
            if chunk.repo == repo and chunk.path in paths and chunk.source_type == "doc":
                for key in mention_index.find_in(chunk.content, self_key=chunk.nkey):
                    edge = Edge(
                        src_key=chunk.nkey,
                        rel="mentions",
                        dst_key=key,
                        repo=repo,
                        path=chunk.path,
                    )
                    edges[edge.src_key, edge.rel, edge.dst_key, edge.path] = edge
        return list(edges.values())

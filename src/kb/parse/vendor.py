"""Vendor documentation under vendor/<vendor>/<version>/<doc>: OpenAPI, PDF and Markdown.

Keys are `vendor:<vendor>:<version>:<doc>#<unit>` so two versions never collide, and the
integration registry (`uses_version`) decides which version answers questions.
"""

import json
import re
from pathlib import PurePosixPath

import yaml

from kb.parse.common import ChunkBuilder
from kb.parse.openapi import OpenAPIChunker
from kb.parse.vendor_registry import RegistryChunker

__all__ = ["RegistryChunker", "VendorChunker", "vendor_parts"]
VENDOR_PATH = re.compile(
    r"(?:^|/)vendor/([a-z0-9][a-z0-9._-]{0,99})/(v[0-9][A-Za-z0-9._-]{0,30})/([^/]+)$"
)
PAGE = re.compile(r"<!-- page (\d+) -->")
HEADING = re.compile(r"(#{1,6})\s+(.+)")


def vendor_parts(path):
    """(vendor, version, document) for a vendor document path, else None."""
    match = VENDOR_PATH.search(path)
    if match is None:
        return None
    document = PurePosixPath(match[3]).stem
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", document):
        return None
    return match[1], match[2], document


class VendorChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None, documents=None):
        self.options = {"branch": branch, "groups": groups}
        self.settings, self.documents = settings, dict(documents or {})
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)
        self.dependencies: set[str] = set()

    def parse(self, repo, path, text, sha):
        self.dependencies = set()
        parts = vendor_parts(path)
        if parts is None:
            return [], []
        vendor, release, document = parts
        prefix = f"vendor:{vendor}:{release}:{document}#"
        suffix = PurePosixPath(path).suffix.lower()
        if suffix in {".yaml", ".yml", ".json"}:
            chunks = self._openapi(repo, path, text, sha, prefix)
        elif suffix in {".pdf", ".md", ".markdown"}:
            chunks = self._sections(repo, path, text, sha, prefix, pdf=suffix == ".pdf")
        else:
            return [], []
        return [chunk.model_copy(update={"vendor_id": vendor}) for chunk in chunks], []

    def _openapi(self, repo, path, text, sha, prefix):
        try:
            document = json.loads(text) if path.endswith(".json") else yaml.safe_load(text)
        except (ValueError, yaml.YAMLError):
            raise ValueError("Invalid vendor API document") from None
        if not isinstance(document, dict) or not ({"openapi", "swagger"} & set(document)):
            return []
        inner = OpenAPIChunker(self.settings, **self.options, documents=self.documents)
        chunks, _ = inner.parse(repo, path, text, sha)  # Vendor APIs are linked by the registry.
        self.dependencies = set(getattr(inner, "dependencies", set()))

        def key(chunk):
            label = "overview" if chunk.artifact_kind == "api_overview" else chunk.nkey[4:]
            return prefix + label

        ids = {c.chunk_id: self.builder.identity(repo, path, key(c), c.part) for c in chunks}
        return [
            self.builder.make(
                repo,
                path,
                sha,
                nkey=key(chunk),
                kind=chunk.artifact_kind,
                content=chunk.content,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                source_type="vendor",
                language="OpenAPI",
                parent_id=ids.get(chunk.parent_id),
                part=chunk.part,
            )
            for chunk in chunks
        ]

    def _sections(self, repo, path, text, sha, prefix, *, pdf):
        """Heading sections without their tables; each table is its own unit."""
        units, stack, tables = [], [], {}
        current = None
        page = 1

        def heading_path():
            return "/".join(title for _, title in stack) or "(preamble)"

        for number, raw in enumerate(text.splitlines(), 1):
            marker = PAGE.fullmatch(raw.strip())
            if marker:
                page = int(marker[1])
                continue
            position = page if pdf else number
            heading = HEADING.fullmatch(raw.strip())
            is_table = raw.lstrip().startswith("|")
            if heading:
                level = len(heading[1])
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, " ".join(heading[2].split())))
                current = {"kind": "section", "key": heading_path(), "lines": [raw]}
                current["start"] = current["end"] = position
                units.append(current)
            elif is_table:
                if current is None or current["kind"] != "table":
                    tables[heading_path()] = tables.get(heading_path(), 0) + 1
                    label = f"{heading_path()}/table-{tables[heading_path()]}"
                    current = {"kind": "table", "key": label, "lines": [], "start": position}
                    units.append(current)
                current["lines"].append(raw)
                current["end"] = position
            elif raw.strip():
                if current is None or current["kind"] == "table":
                    # Text after a table continues its heading's section under a fresh unit.
                    current = {
                        "kind": "section",
                        "key": heading_path(),
                        "lines": [],
                        "start": position,
                    }
                    units.append(current)
                current["lines"].append(raw)
                current["end"] = position
        merged = {}
        for unit in units:
            body = [line for line in unit["lines"] if not HEADING.fullmatch(line.strip())]
            if unit["kind"] == "section" and not body:
                continue  # A bare heading carries nothing a reader needs.
            existing = merged.get(unit["key"])
            if existing is not None and unit["kind"] == "section":
                existing["lines"].extend(unit["lines"])
                existing["end"] = max(existing["end"], unit["end"])
            else:
                merged[unit["key"]] = unit
        return [
            self.builder.make(
                repo,
                path,
                sha,
                nkey=prefix + key,
                kind=unit["kind"],
                content="\n".join(unit["lines"]).strip(),
                start_line=unit["start"],
                end_line=unit["end"],
                source_type="vendor",
                language="PDF" if pdf else "Markdown",
            )
            for key, unit in merged.items()
        ]

"""Integration registry entries (registry/<vendor>.yaml) as `integration:<vendor>`.

Drafted by the local qwen2.5-coder:14b worker from a written contract; review fixed the
adapter regex escaping, a loop variable that shadowed the file path, and error chaining.
"""

import re

import yaml

from kb.models import Edge
from kb.parse.common import ChunkBuilder


class RegistryChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)

    def parse(self, repo, path, text, sha) -> tuple[list, list]:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            raise ValueError("Invalid YAML format") from None
        if not isinstance(data, dict):
            raise ValueError("YAML data must be a dictionary")
        vendor = data.get("integration")
        if not isinstance(vendor, str) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,99}", vendor):
            raise ValueError("Invalid vendor name")
        version = data.get("version")
        if not isinstance(version, str) or not re.fullmatch(r"v[0-9][A-Za-z0-9._-]{0,30}", version):
            raise ValueError("Invalid version format")
        adapter = data.get("adapter")
        if adapter is not None:
            if (
                not isinstance(adapter, str)
                or not re.fullmatch(
                    r"(java|ts|plsql|tf):[A-Za-z0-9_.$#(),<>\[\] /{}:-]{1,500}", adapter
                )
                or ".." in adapter
            ):
                raise ValueError("Invalid adapter format")
        paths = data.get("network_path", [])
        if not isinstance(paths, list) or not all(
            isinstance(path, str) and path.strip() for path in paths
        ):
            raise ValueError("Invalid network path")
        lines = text.splitlines()
        nonblank = [i for i, line in enumerate(lines) if line.strip()]
        if not nonblank:
            raise ValueError("No non-blank lines found")
        chunk = self.builder.make(
            repo,
            path,
            sha,
            nkey=f"integration:{vendor}",
            kind="integration",
            content=text.strip(),
            start_line=nonblank[0] + 1,
            end_line=nonblank[-1] + 1,
            source_type="vendor",
            language="YAML",
        )
        chunk = chunk.model_copy(update={"vendor_id": vendor})
        edges = [
            Edge(
                src_key=f"integration:{vendor}",
                rel="uses_version",
                dst_key=f"vendor:{vendor}:{version}",
                repo=repo,
                path=path,
            ),
        ]
        if adapter:
            edges.append(
                Edge(
                    src_key=f"integration:{vendor}",
                    rel="integrates_with",
                    dst_key=adapter,
                    repo=repo,
                    path=path,
                )
            )
        for route in paths:
            edges.append(
                Edge(
                    src_key=f"integration:{vendor}",
                    rel="network_path",
                    dst_key=f"net:{' '.join(route.split())}",
                    repo=repo,
                    path=path,
                )
            )
        return [chunk], edges

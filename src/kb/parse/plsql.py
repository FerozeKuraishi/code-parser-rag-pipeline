"""Isolated, bounded Oracle PL/SQL parsing using the pinned generated grammar."""

import json
import subprocess
import sys

from kb.config import Chunking
from kb.models import Chunk, Edge
from kb.parse.common import excluded
from kb.parse.java import OversizeUnitError


class PLSQLChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None):
        self.settings = settings or Chunking()
        self.branch, self.groups = branch, ["public"] if groups is None else list(groups)

    def matches(self, path):
        return path.lower().endswith(
            (".sql", ".pls", ".pks", ".pkb", ".pck", ".prc", ".trg")
        ) and not excluded(path)

    def parse(self, repo, path, text, sha):
        if not self.matches(path) or excluded(path, text):
            return [], []
        if len(text.encode()) > 1_000_000:
            raise ValueError("PL/SQL file exceeds parser input limit")
        payload = {
            "repo": repo,
            "path": path,
            "text": text,
            "sha": sha,
            "settings": self.settings.model_dump(),
            "branch": self.branch,
            "groups": self.groups,
        }
        try:
            result = subprocess.run(
                [sys.executable, "-m", "kb.parse.plsql_worker"],
                input=json.dumps(payload, ensure_ascii=False).encode(),
                capture_output=True,
                timeout=45,
                check=False,
            )
            output = json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, ValueError):
            raise ValueError("PL/SQL parsing failed or exceeded its time limit") from None
        if result.returncode or "error" in output:
            if output.get("error") == "OversizeUnitError":
                raise OversizeUnitError("Indivisible PL/SQL unit exceeds the token budget")
            raise ValueError("PL/SQL parsing failed or exceeded resource limits")
        return (
            [Chunk.model_validate(row) for row in output["chunks"]],
            [Edge.model_validate(row) for row in output["edges"]],
        )

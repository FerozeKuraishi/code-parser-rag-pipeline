"""Pinned Git inputs. Never reads source from a mutable working tree."""

import io
import os
import re
import subprocess
import tarfile
from pathlib import Path, PurePosixPath
from typing import Protocol
from urllib.parse import urlsplit


class SourceError(RuntimeError):
    pass


def validate_name(name: str):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", name):
        raise ValueError("Repository name must be a short path-safe identifier")


def validate_url(url: str):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Use a public HTTPS Git URL without credentials")


class SourceRepo(Protocol):
    def head(self, branch: str) -> str: ...
    def snapshot(self, sha: str, target: Path) -> None: ...
    def files(self, sha: str) -> dict[str, str]: ...
    def is_ancestor(self, base: str, head: str) -> bool: ...
    def diff_paths(self, base: str, head: str) -> set[str]: ...


class GitSourceRepo:
    def __init__(self, clone: Path):
        self.clone = clone.resolve()

    def _git(self, *args: str) -> bytes:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
        try:
            return subprocess.run(
                ["git", "-C", str(self.clone), *args],
                env=env,
                check=True,
                capture_output=True,
                timeout=180,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            raise SourceError("Git operation failed; check repository access and branch") from None

    def clone_public(self, url: str, branch: str):
        validate_url(url)
        if branch.startswith("-"):
            raise ValueError("Invalid branch")
        if self.clone.exists():
            if self._git("remote", "get-url", "origin").decode().strip() != url:
                raise SourceError("Clone path already belongs to another repository")
            return
        self.clone.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(
                [
                    "git",
                    "-c",
                    "credential.helper=",
                    "clone",
                    "--single-branch",
                    "--branch",
                    branch,
                    "--",
                    url,
                    str(self.clone),
                ],
                check=True,
                capture_output=True,
                timeout=180,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"},
            )
        except (OSError, subprocess.SubprocessError):
            raise SourceError("Public clone failed; check HTTPS URL and branch") from None

    def head(self, branch: str) -> str:
        self._git("check-ref-format", f"refs/heads/{branch}")
        self._git("fetch", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        return (
            self._git("rev-parse", "--verify", f"refs/remotes/origin/{branch}^{{commit}}")
            .decode()
            .strip()
        )

    def snapshot(self, sha: str, target: Path):
        if not re.fullmatch(r"[0-9a-f]{40,64}", sha):
            raise ValueError("Snapshot requires a full commit SHA")
        archive = self._git("archive", "--format=tar", sha)
        target.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(archive)) as stream:
            for item in stream:
                path = PurePosixPath(item.name)
                if path.is_absolute() or ".." in path.parts or "\\" in item.name:
                    raise SourceError("Archive contains an unsafe path")
                if not item.isfile():
                    continue  # Never follow symlinks, hardlinks, submodules or device nodes.
                destination = (target / item.name).resolve()
                if not destination.is_relative_to(target.resolve()):
                    raise SourceError("Archive path escapes snapshot")
                destination.parent.mkdir(parents=True, exist_ok=True)
                with stream.extractfile(item) as source, destination.open("wb") as output:
                    output.write(source.read())

    def files(self, sha: str) -> dict[str, str]:
        result = {}
        for record in self._git("ls-tree", "-rz", "--full-tree", sha).split(b"\0"):
            if not record:
                continue
            metadata, path = record.split(b"\t", 1)
            mode, kind, digest = metadata.split()
            if kind == b"blob" and mode != b"120000":
                result[path.decode("utf-8")] = digest.decode()
        return result

    def is_ancestor(self, base: str, head: str) -> bool:
        try:
            self._git("merge-base", "--is-ancestor", base, head)
            return True
        except SourceError:
            return False

    def diff_paths(self, base: str, head: str) -> set[str]:
        from kb.gitdiff import parse_name_status_z

        return parse_name_status_z(
            self._git("diff", "--no-ext-diff", "--name-status", "-z", "-M", base, head)
        )

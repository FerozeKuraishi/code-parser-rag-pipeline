import json
import shutil
import subprocess
from pathlib import Path

import pytest

from kb.scan import ScanError, scan_snapshot, verify_scanned
from kb.source import GitSourceRepo, validate_url
from kb.store.fs import FSObjectStore

ROOT = Path(__file__).parents[2]


def test_secret_gate_redacts_and_preserves_lines(tmp_path):
    scanner = shutil.which("gitleaks")
    if not scanner:
        pytest.skip("Bootstrap gitleaks first")
    source = tmp_path / "Fixture.java"
    # Deliberately fake, deterministic high-entropy text; alphabet sequences are
    # excluded by gitleaks' built-in placeholder allowlist.
    import random
    import string

    fake = "ghp_" + "".join(random.Random(17).choices(string.ascii_letters + string.digits, k=36))
    source.write_text(f'class Fixture {{ String token = "{fake}"; }}\n')
    nested = tmp_path / "nested/scan.json"
    nested.parent.mkdir()
    nested.write_text('{"source": "original"}')
    (tmp_path / ".env.production").write_text("password=hidden")
    config = ROOT / "config/gitleaks.toml"
    report = scan_snapshot(tmp_path, scanner, config)
    assert fake not in source.read_text()
    assert "[REDACTED]" in source.read_text()
    assert not (tmp_path / ".env.production").exists()
    assert report["redactions"] >= 1
    assert fake not in json.dumps(report)
    verify_scanned(tmp_path, config)
    nested.write_text('{"source": "changed after scanning"}')
    with pytest.raises(ScanError):
        verify_scanned(tmp_path, config)


def test_scanner_failure_never_creates_success_gate(tmp_path):
    (tmp_path / "A.java").write_text("class A {}")
    with pytest.raises(ScanError):
        scan_snapshot(tmp_path, "/definitely/missing/gitleaks", ROOT / "config/gitleaks.toml")
    assert not (tmp_path / "scan.json").exists()


def test_git_snapshot_ignores_uncommitted_work_and_symlinks(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    git("init", "-b", "main")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "user.name", "Fixture")
    file = repo / "A.java"
    file.write_text("class A {}")
    (repo / "link").symlink_to("/etc/passwd")
    git("add", ".")
    git("commit", "-m", "fixture")
    sha = git("rev-parse", "HEAD")
    file.write_text("uncommitted")
    snapshot = tmp_path / "snapshot"
    source = GitSourceRepo(repo)
    source.snapshot(sha, snapshot)
    assert (snapshot / "A.java").read_text() == "class A {}"
    assert not (snapshot / "link").exists()
    assert "link" not in source.files(sha)


@pytest.mark.parametrize("key", ["../outside", "/etc/passwd", "a/../../outside", "a\\..\\outside"])
def test_store_rejects_path_escape(tmp_path, key):
    with pytest.raises(ValueError):
        FSObjectStore(tmp_path).write_json(key, {})


@pytest.mark.parametrize(
    "url", ["file:///tmp/repo", "https://user:token@github.com/x/y", "ssh://host/x"]
)
def test_source_requires_public_https_url(url):
    with pytest.raises(ValueError):
        validate_url(url)

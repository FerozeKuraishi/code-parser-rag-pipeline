import pytest
from typer.testing import CliRunner

from kb.cli import app
from kb.source import GitSourceRepo, SourceError, validate_commit_sha
from kb.watch import poll_once


class _MemQueue:
    def __init__(self):
        self.items = []

    def enqueue(self, repo, kind):
        self.items.append((repo, kind))
        return len(self.items)


def test_validate_commit_sha_accepts_40_hex_and_rejects_short_or_uppercase():
    sha = "a4cb2c86272265c2916023074a771463f7114104"
    assert validate_commit_sha(sha) == sha
    assert validate_commit_sha("  " + sha.upper() + "  ") == sha
    for bad in ("", "a4cb2c8", "g" * 40, sha + "0", "-a4cb2c86272265c2916023074a771463f711410"):
        with pytest.raises(ValueError, match="40-character"):
            validate_commit_sha(bad)


def test_git_source_resolve_commit_uses_local_object_or_fetches(tmp_path, subprocess_repo=None):
    import subprocess

    remote = tmp_path / "remote"
    remote.mkdir()

    def git(repo, *args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    git(remote, "init", "-b", "main")
    git(remote, "config", "user.email", "test@example.invalid")
    git(remote, "config", "user.name", "Test")
    (remote / "A.java").write_text("class A { int x = 1; }\n")
    git(remote, "add", ".")
    git(remote, "commit", "-m", "first")
    pinned = git(remote, "rev-parse", "HEAD")

    clone = tmp_path / "clone"
    subprocess.check_call(
        ["git", "clone", "--single-branch", "--branch", "main", str(remote), str(clone)]
    )

    (remote / "A.java").write_text("class A { int x = 2; }\n")
    git(remote, "add", ".")
    git(remote, "commit", "-m", "second")
    head = git(remote, "rev-parse", "HEAD")
    assert head != pinned

    source = GitSourceRepo(clone)
    assert source.head("main") == head
    assert source.resolve_commit("main", pinned) == pinned

    with pytest.raises(SourceError):
        source.resolve_commit("main", "f" * 40)


def test_poll_once_respects_pinned_sha_and_skips_matching_pin(monkeypatch, tmp_path):
    pinned = "a4cb2c86272265c2916023074a771463f7114104"
    moved = "0515ec8000000000000000000000000000000000"
    rows = [
        ("pinned-ok", "main", pinned, pinned),
        ("pinned-drifted", "main", moved, pinned),
        ("following", "main", pinned, None),
    ]

    class _FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, *args):
            class _R:
                def fetchall(self_inner):
                    return rows

            return _R()

    calls = []

    class _FakeSource:
        def __init__(self, path):
            self.name = path.name

        def head(self, branch):
            calls.append(("head", self.name))
            return moved

        def resolve_commit(self, branch, sha):
            calls.append(("resolve", self.name, sha))
            return sha

    monkeypatch.setattr("kb.watch.psycopg.connect", lambda *a, **kw: _FakeConn())
    cfg = type(
        "Cfg", (), {"db_url": "postgresql://x", "store": type("S", (), {"root": tmp_path})()}
    )()
    queue = _MemQueue()
    poll_once(cfg, queue, source_factory=_FakeSource)
    # pinned-ok is already at its pinned SHA: no fetch/head call and no sync queued!
    assert ("head", "pinned-ok") not in calls
    assert ("resolve", "pinned-ok", pinned) not in calls
    # pinned-drifted resolves pinned SHA and schedules reconcile/sync back to the pin!
    assert ("resolve", "pinned-drifted", pinned) in calls
    # following checks branch head and queues sync to moved.
    assert ("head", "following") in calls
    assert queue.items == [("pinned-drifted", "reconcile"), ("following", "sync")]


def test_cli_repo_pin_validates_options_and_dispatches(monkeypatch):
    runner = CliRunner()
    res = runner.invoke(app, ["repo", "pin", "--name", "petclinic-rest"])
    assert res.exit_code != 0
    res_both = runner.invoke(
        app,
        ["repo", "pin", "--name", "petclinic-rest", "--sha", "a" * 40, "--clear"],
    )
    assert res_both.exit_code != 0
    seen = []
    monkeypatch.setattr(
        "kb.ingest.pin_repo", lambda cfg, name, sha: seen.append((name, sha)) or sha
    )
    ok = runner.invoke(app, ["repo", "pin", "--name", "petclinic-rest", "--sha", "a" * 40])
    assert ok.exit_code == 0 and seen == [("petclinic-rest", "a" * 40)]
    cleared = runner.invoke(app, ["repo", "pin", "--name", "petclinic-rest", "--clear"])
    assert cleared.exit_code == 0 and seen[-1] == ("petclinic-rest", None)

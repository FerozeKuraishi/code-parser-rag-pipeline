import psycopg
import pytest

from kb.config import load_config
from kb.jobs import PostgresJobQueue
from kb.watch import poll_once

pytestmark = pytest.mark.integration


def test_polling_enqueues_diffs_and_nightly_reconcile_without_duplicate_pending_jobs(
    initialized_db, tmp_path
):
    from pathlib import Path

    url, _ = initialized_db
    cfg = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    cfg.db_url = url
    cfg.store.root = tmp_path
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,acl_groups,last_indexed_sha) "
            "VALUES ('fixture','fixture',ARRAY['public'],'old')"
        )

    class Remote:
        def __init__(self, path):
            pass

        def head(self, branch):
            return "new"

    queue = PostgresJobQueue(url)
    first = poll_once(cfg, queue, nightly=True, source_factory=Remote)
    second = poll_once(cfg, queue, nightly=True, source_factory=Remote)
    assert first == second and len(first) == 2
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT kind FROM kb_job ORDER BY kind").fetchall() == [
            ("reconcile",),
            ("sync",),
        ]


def test_failed_fetch_does_not_stop_other_repositories(initialized_db, tmp_path):
    from pathlib import Path

    from kb.source import SourceError

    url, _ = initialized_db
    cfg = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    cfg.db_url, cfg.store.root = url, tmp_path
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,acl_groups) VALUES "
            "('bad','fixture',ARRAY['public']),('good','fixture',ARRAY['public'])"
        )

    class Remote:
        def __init__(self, path):
            self.path = path

        def head(self, branch):
            if self.path.name == "bad":
                raise SourceError("private source diagnostics")
            return "new"

    errors = []
    jobs = poll_once(cfg, PostgresJobQueue(url), source_factory=Remote, on_error=errors.append)
    assert len(jobs) == 1 and errors == [{"fetch_failed": "bad"}]
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT repo FROM kb_job").fetchall() == [("good",)]

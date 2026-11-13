"""Polling and worker composition; all repository work uses the same update path."""

import time

import psycopg

from kb.ingest import ingest_repo
from kb.jobs import PostgresJobQueue, run_one
from kb.reembed import reembed_repo
from kb.source import GitSourceRepo, SourceError
from kb.store.fs import FSObjectStore
from kb.sync import reconcile_repo, sync_repo


def handlers(config, *, progress=None):
    enriched = config.model_copy(deep=True)
    enriched.generate.summaries_enabled = True
    result = {
        "ingest": lambda repo: ingest_repo(config, repo, progress=progress),
        "enrich": lambda repo: ingest_repo(enriched, repo, stage="enrich", progress=progress),
        "sync": lambda repo: sync_repo(config, repo),
        "reconcile": lambda repo: reconcile_repo(config, repo),
    }
    for model, settings in config.embed.models.items():
        if settings.enabled:
            result["reembed:" + model] = lambda repo, model=model: reembed_repo(config, repo, model)
    return result


def poll_once(config, queue, *, nightly=False, source_factory=GitSourceRepo, on_error=None):
    store = FSObjectStore(config.store.root)
    with psycopg.connect(config.db_url, connect_timeout=20) as conn:
        repos = conn.execute(
            "SELECT repo,branch,last_indexed_sha FROM kb_repo ORDER BY repo"
        ).fetchall()
    scheduled = []
    for repo, branch, watermark in repos:
        source = source_factory(store.path(f"repos/{repo}"))
        try:
            head = source.head(branch)
        except SourceError:
            if on_error:
                on_error({"fetch_failed": repo})
            continue
        if head != watermark:
            scheduled.append(queue.enqueue(repo, "sync"))
        if nightly:
            scheduled.append(queue.enqueue(repo, "reconcile"))
    return scheduled


def watch(config, *, once=False, progress=None):
    queue = PostgresJobQueue(config.db_url)
    next_reconcile = 0.0
    while True:
        due = time.monotonic() >= next_reconcile
        jobs = poll_once(config, queue, nightly=due, on_error=progress)
        if due:
            next_reconcile = time.monotonic() + 86400
        if progress:
            progress({"scheduled": jobs})
        while (outcome := run_one(queue, handlers(config))) is not None:
            if progress:
                progress(outcome)
        if once:
            return
        time.sleep(config.sync.poll_seconds)

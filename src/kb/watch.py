"""Polling and worker composition; all repository work uses the same update path."""

import time

import psycopg

from kb.ingest import ingest_repo
from kb.jobs import PostgresJobQueue, run_one
from kb.load import purge_retired
from kb.providers import create_store
from kb.reembed import reembed_repo
from kb.source import GitSourceRepo, SourceError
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
    store = create_store(config)
    with psycopg.connect(config.db_url, connect_timeout=20) as conn:
        repos = conn.execute(
            "SELECT repo,branch,last_indexed_sha,pinned_sha FROM kb_repo ORDER BY repo"
        ).fetchall()
    scheduled = []
    for row in repos:
        repo, branch, watermark = row[0], row[1], row[2]
        pinned = row[3] if len(row) > 3 else None
        source = source_factory(store.path(f"repos/{repo}"))
        if pinned:
            if watermark != pinned:
                try:
                    if hasattr(source, "resolve_commit"):
                        source.resolve_commit(branch, pinned)
                except SourceError:
                    if on_error:
                        on_error({"fetch_failed": repo})
                    continue
                scheduled.append(queue.enqueue(repo, "reconcile"))
            elif nightly:
                scheduled.append(queue.enqueue(repo, "reconcile"))
            continue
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
    queue = PostgresJobQueue(config.db_url, retry_delay_seconds=5.0)
    next_reconcile = 0.0
    while True:
        due = time.monotonic() >= next_reconcile
        if due:
            purge_retired(config.db_url, config.sync.retire_purge_days)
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

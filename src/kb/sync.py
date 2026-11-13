"""Incremental and blob-manifest reconciliation entry points."""

from kb.ingest import ingest_repo


def sync_repo(config, repo, *, embedder=None, source=None, generator=None):
    return ingest_repo(
        config, repo, embedder=embedder, source=source, generator=generator, mode="sync"
    )


def reconcile_repo(config, repo, *, embedder=None, source=None, generator=None):
    return ingest_repo(
        config, repo, embedder=embedder, source=source, generator=generator, mode="reconcile"
    )

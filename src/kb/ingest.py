"""M1 snapshot → scan → Java parse → embed → atomic load, with resumable stage files."""

import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import psycopg
from filelock import FileLock
from psycopg import sql
from psycopg.rows import dict_row

from kb.citations import context_citations
from kb.config import Config
from kb.embed.cache import prepare_vectors
from kb.enrich.summarize import enrich
from kb.load import CHUNK_COLUMNS, publish
from kb.models import Chunk, IngestResult
from kb.parse.graph_refresh import extra_graph_paths
from kb.parse.registry import (
    ParserRegistry,
    expand_dependencies,
    registry_version,
    repo_includes,
    snapshot_documents,
)
from kb.policy import publication_key, publication_matches, source_policy
from kb.providers import create_store
from kb.scan import ScanError, scan_snapshot, verify_scanned
from kb.source import (
    GitSourceRepo,
    validate_commit_sha,
    validate_local,
    validate_name,
    validate_url,
)


def register_repo(
    config: Config,
    url: str,
    name: str,
    branch: str,
    groups: list[str],
    *,
    local=False,
    pinned_sha: str | None = None,
):
    validate_name(name)
    validate_local(url) if local else validate_url(url)
    pinned = validate_commit_sha(pinned_sha) if pinned_sha is not None else None
    if not groups or any(not group.strip() or "," in group for group in groups):
        raise ValueError("Repository needs nonempty ACL groups")
    store = create_store(config)
    repo_source = GitSourceRepo(store.path(f"repos/{name}"))
    repo_source.clone_public(url, branch, local=local)
    if pinned is not None:
        repo_source.resolve_commit(branch, pinned)
    with psycopg.connect(config.db_url, connect_timeout=20) as conn:
        existing = conn.execute(
            "SELECT url, branch, acl_groups, pinned_sha FROM kb_repo WHERE repo=%s", (name,)
        ).fetchone()
        if existing and (
            existing[:3] != (url, branch, groups)
            or (pinned is not None and existing[3] not in (None, pinned))
        ):
            raise ValueError("Repository already registered with different settings")
        if existing and pinned is not None and existing[3] is None:
            conn.execute("UPDATE kb_repo SET pinned_sha=%s WHERE repo=%s", (pinned, name))
        else:
            conn.execute(
                """INSERT INTO kb_repo (repo,url,branch,acl_groups,pinned_sha)
                           VALUES (%s,%s,%s,%s,%s) ON CONFLICT (repo) DO NOTHING""",
                (name, url, branch, groups, pinned),
            )


def pin_repo(config: Config, name: str, sha: str | None) -> str | None:
    validate_name(name)
    pinned = validate_commit_sha(sha) if sha is not None else None
    store = create_store(config)
    lock = store.path(f".locks/{name}.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(lock, timeout=30):
        with psycopg.connect(config.db_url, connect_timeout=20) as conn:
            row = conn.execute("SELECT branch FROM kb_repo WHERE repo=%s", (name,)).fetchone()
            if row is None:
                raise ValueError("Repository is not registered; run kb repo add")
            if pinned is not None:
                GitSourceRepo(store.path(f"repos/{name}")).resolve_commit(row[0], pinned)
            conn.execute("UPDATE kb_repo SET pinned_sha=%s WHERE repo=%s", (pinned, name))
    return pinned


def repo_names(config: Config) -> list[str]:
    with psycopg.connect(config.db_url, connect_timeout=20) as conn:
        return [row[0] for row in conn.execute("SELECT repo FROM kb_repo ORDER BY repo")]


def _context_items(config, store, source, sha, chunks):
    """Layer 4 items: reviewer from the commit that merged each file, status from citations."""
    with psycopg.connect(config.db_url, connect_timeout=20) as conn:
        citations, status = context_citations(conn, store, chunks)
    reviewed, updated = {}, []
    for chunk in chunks:
        if chunk.layer == 4:
            if chunk.path not in reviewed:
                reviewed[chunk.path] = source.last_change(sha, chunk.path)
            author, when = reviewed[chunk.path]
            chunk = chunk.model_copy(
                update={
                    "status": status[chunk.chunk_id],
                    "reviewed_by": author,
                    "reviewed_at": datetime.fromisoformat(when),
                }
            )
        updated.append(chunk)
    return updated, citations


def ingest_repo(
    config: Config,
    repo: str,
    *,
    embedder=None,
    source=None,
    mode: str = "ingest",
    stage: str = "all",
    generator=None,
    progress=None,
) -> IngestResult:
    if mode not in {"ingest", "sync", "reconcile"}:
        raise ValueError("Unknown update mode")
    if stage not in {"all", "enrich"}:
        raise ValueError("Unknown ingestion stage")
    validate_name(repo)
    store = create_store(config)
    lock = store.path(f".locks/{repo}.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(lock, timeout=30):
        with psycopg.connect(config.db_url, connect_timeout=20, row_factory=dict_row) as conn:
            registered = conn.execute("SELECT * FROM kb_repo WHERE repo=%s", (repo,)).fetchone()
            if registered is None:
                raise ValueError("Repository is not registered; run kb repo add")
            old_files = {
                row["path"]: row["blob_sha"]
                for row in conn.execute("SELECT path,blob_sha FROM kb_file WHERE repo=%s", (repo,))
            }
            rows = conn.execute(
                sql.SQL("SELECT {} FROM kb_chunk WHERE repo=%s AND is_current").format(
                    sql.SQL(",").join(map(sql.Identifier, CHUNK_COLUMNS))
                ),
                (repo,),
            ).fetchall()
        existing = [
            Chunk.model_validate({**row, "content_hash": bytes(row["content_hash"]).hex()})
            for row in rows
        ]
        source = source or GitSourceRepo(store.path(f"repos/{repo}"))
        policy = source_policy(config)
        policy_changed = not publication_matches(
            store, repo, registered["last_indexed_sha"], policy
        )
        try:
            old_dependencies = store.read_json(
                publication_key(repo, registered["last_indexed_sha"])
            ).get("dependencies", {})
        except (OSError, ValueError, TypeError, AttributeError):
            old_dependencies = {}
        if stage == "enrich" and policy_changed:
            raise ValueError("Source policy changed; run sync or full ingest before enrichment")
        if stage == "enrich" and registered["last_indexed_sha"] is None:
            raise ValueError("Enrichment needs a published source generation")
        pinned_sha = registered.get("pinned_sha")
        if stage == "enrich":
            sha = registered["last_indexed_sha"]
        elif pinned_sha:
            sha = (
                source.resolve_commit(registered["branch"], pinned_sha)
                if hasattr(source, "resolve_commit")
                else pinned_sha
            )
        else:
            sha = source.head(registered["branch"])
        if (
            mode == "sync"
            and stage == "all"
            and sha == registered["last_indexed_sha"]
            and registered["chunker_version"] == registry_version()
            and not policy_changed
            and all(
                sorted(chunk.acl_groups) == sorted(registered["acl_groups"]) for chunk in existing
            )
        ):
            return IngestResult(repo, sha, 0, len(existing), 0, len(existing), 0, mode)
        files = old_files if stage == "enrich" else source.files(sha)
        changed = set() if stage == "enrich" else None
        if stage == "all" and mode != "ingest" and registered["last_indexed_sha"] is not None:
            if policy_changed or registered["chunker_version"] != registry_version():
                mode = "ingest"
            elif mode == "reconcile" or not source.is_ancestor(registered["last_indexed_sha"], sha):
                mode = "reconcile"
                changed = {
                    path
                    for path in old_files.keys() | files.keys()
                    if old_files.get(path) != files.get(path)
                }
            else:
                changed = source.diff_paths(registered["last_indexed_sha"], sha)
        snapshot = store.path(f"raw/{repo}/{sha}")
        scanner_config = config.project_root / "config/gitleaks.toml"
        try:
            if policy_changed:
                raise ScanError("Published scan policy changed; rescan the pinned input")
            verify_scanned(snapshot, scanner_config)
        except ScanError:
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="staging-", dir=snapshot.parent) as staging:
                staged_tree = Path(staging) / "tree"
                source.snapshot(sha, staged_tree)
                scan_snapshot(staged_tree, config.gitleaks_path, scanner_config)
                if snapshot.exists():
                    # snapshot is already resolved and constrained by FSObjectStore.path().
                    shutil.rmtree(snapshot)
                staged_tree.rename(snapshot)
        verify_scanned(snapshot, scanner_config)
        documents = (
            snapshot_documents(snapshot, include=repo_includes(config, repo))
            if stage == "all"
            else {}
        )
        chunker = ParserRegistry(
            config.chunking,
            branch=registered["branch"],
            groups=registered["acl_groups"],
            documents=documents,
        )
        changed = expand_dependencies(changed, old_dependencies)
        chunks = [
            chunk.model_copy(update={"commit_sha": sha, "acl_groups": registered["acl_groups"]})
            for chunk in existing
            if changed is not None and chunk.path not in changed
        ]
        edges = []
        parsed_files = 0
        parsed_paths = set()
        for relative, text in documents.items():
            if changed is not None and relative not in changed:
                continue
            parsed, parsed_edges, matched = chunker.parse(repo, relative, text, sha)
            chunks.extend(parsed)
            edges.extend(parsed_edges)
            parsed_files += int(matched)
            parsed_paths.add(relative)
        extra = (
            extra_graph_paths(repo, documents, existing, chunks, changed)
            if stage == "all" and changed
            else set()
        )
        edges.extend(chunker.graph(repo, parsed_paths | extra, chunks))
        dependencies = (
            {}
            if changed is None
            else {
                path: targets for path, targets in old_dependencies.items() if path not in changed
            }
        )
        dependencies.update(chunker.dependencies)
        for path in extra:
            dependencies[path] = sorted(
                set(old_dependencies.get(path, [])) | set(chunker.dependencies.get(path, []))
            )
        # Summaries whose parent code is unchanged remain valid even in a changed file.
        previous = {chunk.chunk_id: chunk for chunk in existing}
        current = {chunk.chunk_id: chunk for chunk in chunks}
        for summary in existing:
            if (
                summary.layer != 2
                or summary.chunk_id in current
                or summary.parent_id not in current
            ):
                continue
            parent = current[summary.parent_id]
            old_parent = previous.get(summary.parent_id)
            if old_parent is not None and old_parent.content_hash == parent.content_hash:
                chunks.append(
                    summary.model_copy(
                        update={
                            "commit_sha": sha,
                            "start_line": parent.start_line,
                            "end_line": parent.end_line,
                            "acl_groups": registered["acl_groups"],
                        }
                    )
                )
        chunks = enrich(config, chunks, store, generator=generator, progress=progress)
        citations = None
        if any(chunk.layer == 4 for chunk in chunks):
            chunks, citations = _context_items(config, store, source, sha, chunks)
        prefix = f"chunks/{repo}/{sha}"
        store.write_jsonl(
            f"{prefix}/chunks.jsonl", (chunk.model_dump(mode="json") for chunk in chunks)
        )
        store.write_jsonl(
            f"{prefix}/summaries.jsonl",
            (chunk.model_dump(mode="json") for chunk in chunks if chunk.layer == 2),
        )
        store.write_jsonl(f"{prefix}/edges.jsonl", (edge.model_dump() for edge in edges))
        model = config.embed.active
        vectors, missing, model_key = prepare_vectors(
            config, repo, chunks, store, embedder=embedder
        )
        store.write_jsonl(
            f"{prefix}/embeddings/{model_key}.jsonl",
            (
                {
                    "chunk_id": chunk.chunk_id,
                    "content_hash": chunk.content_hash,
                    "embed_model": model,
                    "vector": vectors[chunk.chunk_id],
                }
                for chunk in chunks
            ),
        )
        # Catch source-tree changes between scanning/parsing and publication.
        verify_scanned(snapshot, scanner_config)
        if source_policy(config) != policy:
            raise RuntimeError("Source policy changed during staging; retry ingestion")
        # Remove the old marker before commit, including same-SHA rebuilds. A crash
        # after commit must force a safe reparse rather than validate an older policy.
        store.path(publication_key(repo, sha)).unlink(missing_ok=True)
        retired = publish(
            config.db_url,
            repo,
            sha,
            registered["last_indexed_sha"],
            chunks,
            vectors,
            model,
            files,
            changed_paths=None if changed is None else changed | extra,
            edges=edges,
            citations=citations,
            chunker_version=registered["chunker_version"] if stage == "enrich" else chunker.version,
        )
        store.write_json(
            publication_key(repo, sha), {"policy": policy, "dependencies": dependencies}
        )
        result = IngestResult(
            repo,
            sha,
            parsed_files,
            len(chunks),
            len(missing),
            len(chunks) - len(missing),
            retired,
            mode,
            embedded_source=sum(chunk.layer == 1 for chunk in missing),
            embedded_summary=sum(chunk.layer == 2 for chunk in missing),
        )
        store.write_json(f"{prefix}/result.json", result.__dict__)
        return result

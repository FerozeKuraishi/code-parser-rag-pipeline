"""Content-based symbol citation hashes shared by synchronization and context packs."""

import hashlib
import json


def current_hashes(conn, repo: str) -> dict[str, bytes]:
    grouped = {}
    for key, digest in conn.execute(
        """
        SELECT nkey,content_hash FROM kb_chunk WHERE repo=%s AND is_current
        ORDER BY nkey,part,chunk_id
    """,
        (repo,),
    ):
        grouped.setdefault(key, hashlib.sha256()).update(bytes(digest))
    return {key: digest.digest() for key, digest in grouped.items()}


def mark_stale(conn, before: dict[str, bytes], after: dict[str, bytes]):
    for key in before.keys() | after.keys():
        if before.get(key) == after.get(key):
            continue
        conn.execute(
            """
            UPDATE kb_chunk item SET status='stale'
            FROM kb_citation citation
            WHERE citation.item_id=item.chunk_id AND citation.nkey=%s
                AND item.layer=4 AND item.is_current
                AND (%s::bytea IS NULL OR citation.cited_hash<>%s::bytea)
        """,
            (key, after.get(key), after.get(key)),
        )


def nkey_hash(conn, store, nkey, commit=None):
    """(hash, resolved commit) over every current part of nkey, or at an indexed older commit.

    Uses the same ordering as current_hashes so values compare directly. Returns (None, commit)
    when the key is missing, ambiguous across repositories, or its commit was never indexed.
    """
    rows = conn.execute(
        "SELECT DISTINCT repo,commit_sha FROM kb_chunk "
        "WHERE nkey=%s AND is_current AND layer IN (1,2)",
        (nkey,),
    ).fetchall()
    if len(rows) != 1:
        return None, commit
    repo, current = rows[0]
    digest = hashlib.sha256()
    if commit is None or current.startswith(commit):
        for (value,) in conn.execute(
            "SELECT content_hash FROM kb_chunk WHERE repo=%s AND nkey=%s AND is_current "
            "ORDER BY part,chunk_id",
            (repo, nkey),
        ):
            digest.update(bytes(value))
        return digest.digest(), current
    # Stage outputs are kept per commit, so the hash at the cited commit is reproducible.
    base = store.path(f"chunks/{repo}")
    found = (
        [d for d in base.iterdir() if d.is_dir() and d.name.startswith(commit)]
        if base.is_dir()
        else []
    )
    if len(found) != 1 or not (found[0] / "chunks.jsonl").is_file():
        return None, commit
    parts = sorted(
        (record["part"], record["chunk_id"], record["content_hash"])
        for record in map(json.loads, (found[0] / "chunks.jsonl").read_text("utf-8").splitlines())
        if record.get("nkey") == nkey
    )
    if not parts:
        return None, found[0].name
    for _, _, value in parts:
        digest.update(bytes.fromhex(value))
    return digest.digest(), found[0].name


def context_citations(conn, store, chunks):
    """kb_citation rows and verified/stale status for every layer 4 item in chunks."""
    from kb.parse.context import front_matter, parse_cites

    rows, status, memo = [], {}, {}

    def cached(key, commit):
        if (key, commit) not in memo:
            memo[key, commit] = nkey_hash(conn, store, key, commit)
        return memo[key, commit]

    for chunk in chunks:
        if chunk.layer != 4:
            continue
        stale, seen = False, set()
        for key, commit in parse_cites(front_matter(chunk.content)[0]):
            if key in seen:
                continue
            seen.add(key)
            cited, resolved = cached(key, commit)
            current, _ = cached(key, None)
            rows.append((chunk.chunk_id, key, resolved or commit or "", cited or b""))
            stale |= cited is None or cited != current
        status[chunk.chunk_id] = "stale" if stale else "verified"
    return rows, status

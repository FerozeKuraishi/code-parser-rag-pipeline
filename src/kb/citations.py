"""Content-based symbol citation hashes shared by synchronization and context packs."""

import hashlib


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

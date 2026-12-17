"""Publish a complete repo generation atomically after all expensive work succeeds."""

import hashlib

import psycopg
from psycopg import sql

from kb.citations import current_hashes, mark_stale
from kb.models import Chunk

CHUNK_COLUMNS = (
    "chunk_id",
    "nkey",
    "source_type",
    "artifact_kind",
    "layer",
    "repo",
    "path",
    "commit_sha",
    "symbol",
    "parent_id",
    "part",
    "start_line",
    "end_line",
    "acl_groups",
    "content",
    "embed_text",
    "lexical_text",
    "content_hash",
    "chunker_version",
    "generator_model",
    "prompt_version",
    "generated_at",
    "status",
    "domain",
    "vendor_id",
    "reviewed_by",
    "reviewed_at",
)
EMBED_COLUMNS = ("chunk_id", "embed_model", "content_hash", "acl_groups", "embedding")


def publish(
    db_url: str,
    repo: str,
    sha: str,
    expected_sha: str | None,
    chunks: list[Chunk],
    vectors: dict[str, list[float]],
    model: str,
    files: dict[str, str],
    *,
    changed_paths: set[str] | None = None,
    edges=None,
    chunker_version: int = 1,
    citations=None,
) -> int:
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise ValueError("Duplicate chunk identities")
    columns = sql.SQL(",").join(map(sql.Identifier, CHUNK_COLUMNS))
    with psycopg.connect(db_url, connect_timeout=20) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (repo,))
        current = conn.execute(
            "SELECT last_indexed_sha FROM kb_repo WHERE repo=%s FOR UPDATE", (repo,)
        ).fetchone()
        if current is None or current[0] != expected_sha:
            raise RuntimeError("Repository index changed during staging; retry ingestion")
        before = current_hashes(conn, repo)
        conn.execute(
            "CREATE TEMP TABLE kb_stage_chunk "
            "(LIKE kb_chunk INCLUDING DEFAULTS INCLUDING GENERATED) ON COMMIT DROP"
        )
        conn.execute(
            "CREATE TEMP TABLE kb_stage_embedding "
            "(LIKE kb_embedding INCLUDING DEFAULTS) ON COMMIT DROP"
        )
        with conn.cursor().copy(
            sql.SQL("COPY kb_stage_chunk ({}) FROM STDIN").format(columns)
        ) as copy:
            for chunk in chunks:
                values = chunk.model_dump()
                values["content_hash"] = bytes.fromhex(chunk.content_hash)
                copy.write_row([values[column] for column in CHUNK_COLUMNS])
        with conn.cursor().copy(
            sql.SQL("COPY kb_stage_embedding ({}) FROM STDIN").format(
                sql.SQL(",").join(map(sql.Identifier, EMBED_COLUMNS))
            )
        ) as copy:
            for chunk in chunks:
                copy.write_row(
                    (
                        chunk.chunk_id,
                        model,
                        bytes.fromhex(chunk.content_hash),
                        chunk.acl_groups,
                        str(vectors[chunk.chunk_id]),
                    )
                )
        retired = conn.execute(
            """
            UPDATE kb_chunk c SET is_current=false, retired_at=now()
            WHERE repo=%s AND is_current AND NOT EXISTS (
                SELECT FROM kb_stage_chunk s WHERE s.chunk_id=c.chunk_id)
        """,
            (repo,),
        ).rowcount
        assignments = sql.SQL(",").join(
            sql.SQL("{}=EXCLUDED.{}").format(sql.Identifier(column), sql.Identifier(column))
            for column in CHUNK_COLUMNS
            if column != "chunk_id"
        )
        conn.execute(
            sql.SQL("""
            INSERT INTO kb_chunk ({cols}) SELECT {cols} FROM kb_stage_chunk WHERE true
            ON CONFLICT (chunk_id) DO UPDATE SET {assignments}, is_current=true, retired_at=NULL
        """).format(cols=columns, assignments=assignments)
        )
        conn.execute(
            """
            UPDATE kb_embedding e SET is_current=false FROM kb_chunk c
            WHERE e.chunk_id=c.chunk_id AND c.repo=%s AND e.is_current
                AND (NOT c.is_current OR e.content_hash<>c.content_hash)
        """,
            (repo,),
        )
        embed_columns = sql.SQL(",").join(map(sql.Identifier, EMBED_COLUMNS))
        conn.execute(
            sql.SQL("""
            INSERT INTO kb_embedding ({cols}) SELECT {cols} FROM kb_stage_embedding WHERE true
            ON CONFLICT (chunk_id,embed_model) DO UPDATE SET
                content_hash=EXCLUDED.content_hash, acl_groups=EXCLUDED.acl_groups,
                embedding=EXCLUDED.embedding, is_current=true
            WHERE kb_embedding.content_hash IS DISTINCT FROM EXCLUDED.content_hash
                OR kb_embedding.acl_groups IS DISTINCT FROM EXCLUDED.acl_groups
                OR NOT kb_embedding.is_current
        """).format(cols=embed_columns)
        )
        conn.execute(
            "UPDATE kb_embedding e SET is_current=c.is_current, acl_groups=c.acl_groups "
            "FROM kb_chunk c WHERE e.chunk_id=c.chunk_id AND c.repo=%s "
            "AND e.content_hash=c.content_hash "
            "AND (e.is_current IS DISTINCT FROM c.is_current "
            "OR e.acl_groups IS DISTINCT FROM c.acl_groups)",
            (repo,),
        )
        conn.execute("DELETE FROM kb_file WHERE repo=%s", (repo,))
        with conn.cursor().copy("COPY kb_file (repo,path,blob_sha) FROM STDIN") as copy:
            for path, digest in sorted(files.items()):
                copy.write_row((repo, path, digest))
        if changed_paths is None:
            conn.execute("DELETE FROM kb_edge WHERE repo=%s", (repo,))
        else:
            conn.execute(
                "DELETE FROM kb_edge WHERE repo=%s AND path=ANY(%s)", (repo, sorted(changed_paths))
            )
        if edges:
            with conn.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO kb_edge (src_key,rel,dst_key,repo,path)
                    VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    [(e.src_key, e.rel, e.dst_key, e.repo, e.path) for e in edges],
                )
        if citations is not None:
            # A context repo's citations are rebuilt with its items, atomically.
            conn.execute(
                "DELETE FROM kb_citation WHERE item_id IN "
                "(SELECT chunk_id FROM kb_chunk WHERE repo=%s)",
                (repo,),
            )
            with conn.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO kb_citation (item_id,nkey,cited_commit,cited_hash) "
                    "VALUES (%s,%s,%s,%s)",
                    citations,
                )
        mark_stale(conn, before, current_hashes(conn, repo))
        index = "kb_emb_" + hashlib.sha256(model.encode()).hexdigest()[:16]
        conn.execute(
            sql.SQL("""
            CREATE INDEX IF NOT EXISTS {} ON kb_embedding USING hnsw
                (embedding halfvec_cosine_ops) WITH (m=16, ef_construction=64)
                WHERE embed_model={}
        """).format(sql.Identifier(index), sql.Literal(model))
        )
        conn.execute(
            """UPDATE kb_repo SET last_indexed_sha=%s, last_indexed_at=now(),
                      chunker_version=%s WHERE repo=%s""",
            (sha, chunker_version, repo),
        )
    return retired


def purge_retired(db_url: str, days: int) -> int:
    if days <= 0:
        raise ValueError("Retention days must be positive")
    with psycopg.connect(db_url, connect_timeout=20) as conn:
        return conn.execute(
            "DELETE FROM kb_chunk WHERE NOT is_current "
            "AND retired_at IS NOT NULL "
            "AND retired_at < now() - make_interval(days => %s)",
            (days,),
        ).rowcount

"""Add another model's vectors without fetching, scanning or reparsing source."""

from dataclasses import dataclass

import psycopg
from filelock import FileLock
from psycopg import sql
from psycopg.rows import dict_row

from kb.embed.cache import prepare_vectors
from kb.load import CHUNK_COLUMNS, EMBED_COLUMNS
from kb.models import Chunk
from kb.policy import publication_matches, source_policy
from kb.source import validate_name
from kb.store.fs import FSObjectStore


@dataclass(frozen=True)
class ReembedResult:
    repo: str
    model: str
    chunks: int
    embedded: int
    reused: int


def reembed_repo(config, repo, model, *, embedder=None):
    validate_name(repo)
    if model not in config.embed.models or not config.embed.models[model].enabled:
        raise ValueError("Embedding model must be configured and enabled")
    selected = config.model_copy(deep=True)
    selected.embed.active = model
    store = FSObjectStore(config.store.root)
    lock = store.path(f".locks/{repo}.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    columns = sql.SQL(",").join(map(sql.Identifier, CHUNK_COLUMNS))
    with FileLock(lock, timeout=30):
        with psycopg.connect(config.db_url, connect_timeout=20, row_factory=dict_row) as conn:
            registered = conn.execute(
                "SELECT last_indexed_sha FROM kb_repo WHERE repo=%s", (repo,)
            ).fetchone()
            if registered is None:
                raise ValueError("Repository is not registered")
            rows = conn.execute(
                sql.SQL("SELECT {} FROM kb_chunk WHERE repo=%s AND is_current").format(columns),
                (repo,),
            ).fetchall()
        policy = source_policy(config)
        if not publication_matches(store, repo, registered["last_indexed_sha"], policy):
            raise ValueError("Source policy changed; run sync or ingest before re-embedding")
        chunks = [
            Chunk.model_validate({**row, "content_hash": bytes(row["content_hash"]).hex()})
            for row in rows
        ]
        vectors, missing, model_key = prepare_vectors(
            selected, repo, chunks, store, embedder=embedder
        )
        expected = sorted((c.chunk_id, c.content_hash, sorted(c.acl_groups)) for c in chunks)
        if source_policy(config) != policy:
            raise RuntimeError("Source policy changed during re-embedding; retry after sync")
        with psycopg.connect(config.db_url, connect_timeout=20) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (repo,))
            current = conn.execute(
                "SELECT chunk_id,content_hash,acl_groups FROM kb_chunk "
                "WHERE repo=%s AND is_current",
                (repo,),
            ).fetchall()
            actual = sorted(
                (cid, bytes(digest).hex(), sorted(groups)) for cid, digest, groups in current
            )
            if actual != expected:
                raise RuntimeError("Source generation changed during re-embedding; retry")
            conn.execute(
                "CREATE TEMP TABLE kb_reembed (LIKE kb_embedding INCLUDING DEFAULTS) ON COMMIT DROP"
            )
            embed_columns = sql.SQL(",").join(map(sql.Identifier, EMBED_COLUMNS))
            with conn.cursor().copy(
                sql.SQL("COPY kb_reembed ({}) FROM STDIN").format(embed_columns)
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
            conn.execute(
                sql.SQL("""
                INSERT INTO kb_embedding ({cols}) SELECT {cols} FROM kb_reembed WHERE true
                ON CONFLICT (chunk_id,embed_model) DO UPDATE SET
                    content_hash=EXCLUDED.content_hash,embedding=EXCLUDED.embedding,
                    acl_groups=EXCLUDED.acl_groups,is_current=true
                WHERE kb_embedding.content_hash IS DISTINCT FROM EXCLUDED.content_hash
                    OR kb_embedding.acl_groups IS DISTINCT FROM EXCLUDED.acl_groups
                    OR NOT kb_embedding.is_current
            """).format(cols=embed_columns)
            )
            conn.execute(
                sql.SQL("""
                CREATE INDEX IF NOT EXISTS {} ON kb_embedding USING hnsw
                    (embedding halfvec_cosine_ops) WITH (m=16,ef_construction=64)
                    WHERE embed_model={}
            """).format(sql.Identifier("kb_emb_" + model_key[:16]), sql.Literal(model))
            )
        return ReembedResult(repo, model, len(chunks), len(missing), len(chunks) - len(missing))

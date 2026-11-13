import math

import psycopg
from psycopg import sql

from kb.config import Config
from kb.embed.ollama import OllamaEmbedder
from kb.models import SearchHit
from kb.retrieve.results import render_hits

# Spec kb_chunk.source_type values.
SOURCE_TYPES = frozenset(
    {"code", "api", "event", "db", "plsql", "iac", "config", "doc", "vendor", "context", "change"}
)


# Vendor docs answer questions only for the version the integration registry pins
# (`integration:<vendor> -uses_version-> vendor:<vendor>:<version>`); unpinned vendors pass.
PINNED_VENDOR = """
                    AND (c.source_type<>'vendor' OR c.vendor_id IS NULL
                        OR c.nkey LIKE 'integration:%%'
                        OR NOT EXISTS (SELECT FROM kb_edge pin
                            WHERE pin.src_key='integration:'||c.vendor_id
                            AND pin.rel='uses_version')
                        OR EXISTS (SELECT FROM kb_edge pin
                            WHERE pin.src_key='integration:'||c.vendor_id
                            AND pin.rel='uses_version'
                            AND pin.dst_key='vendor:'||c.vendor_id||':'||split_part(c.nkey,':',3)))
"""


def validate_source_types(source_types):
    """None means all types; otherwise a nonempty sorted list of known types."""
    if source_types is None:
        return None
    values = sorted(set(source_types))
    if not values or not set(values) <= SOURCE_TYPES:
        raise ValueError("Unknown source type filter")
    return values


def search_vector(
    config: Config,
    query: str,
    *,
    groups: list[str],
    repo: str | None = None,
    k: int | None = None,
    embedder=None,
    source_types: list[str] | None = None,
) -> list[SearchHit]:
    limit = config.search.final_k if k is None else k
    if not 1 <= limit <= 100 or not query.strip():
        raise ValueError("Search needs a nonempty question and k between 1 and 100")
    if not groups or any(not group.strip() or "," in group for group in groups):
        raise ValueError("Search needs explicit valid ACL groups")
    owned = embedder is None
    embedder = embedder or OllamaEmbedder(config)
    try:
        vector = embedder.embed_query(query)
    finally:
        if owned:
            embedder.close()
    if (
        len(vector) != 1024
        or any(type(v) not in (float, int) or not math.isfinite(v) for v in vector)
        or math.hypot(*vector) == 0
    ):
        raise ValueError("Invalid query embedding")
    model = config.embed.active  # Config validation guarantees membership in the allowlist.
    if model not in config.embed.models:
        raise ValueError("Unconfigured embedding model")
    with psycopg.connect(config.reader_db_url, connect_timeout=20) as conn:
        conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
        conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
        conn.execute("SET LOCAL hnsw.ef_search = 100")
        results = conn.execute(
            sql.SQL(
                """
            WITH candidates AS (
                SELECT c.chunk_id,COALESCE(p.chunk_id,c.chunk_id) AS source_id,
                    e.embedding <=> %(vector)s::halfvec(1024) AS distance
                FROM kb_embedding e JOIN kb_chunk c ON c.chunk_id=e.chunk_id
                LEFT JOIN kb_chunk p ON c.layer=2 AND p.chunk_id=c.parent_id AND p.is_current
                WHERE e.embed_model={model} AND e.is_current AND c.is_current
                    AND (%(summaries)s OR c.layer<>2)
                    AND (c.layer<>2 OR p.chunk_id IS NOT NULL)
                    AND e.content_hash=c.content_hash
                    AND (%(repo)s::text IS NULL OR c.repo=%(repo)s)
                    AND (%(types)s::text[] IS NULL OR c.source_type=ANY(%(types)s))
            """
                + PINNED_VENDOR
                + """
                ORDER BY e.embedding <=> %(vector)s::halfvec(1024) LIMIT %(candidates)s
            ), best AS (
                -- One result per artifact: split parts share repo/path/nkey; keep the best part.
                SELECT DISTINCT ON (s.repo,s.path,s.nkey) c.source_id,c.distance
                FROM candidates c JOIN kb_chunk s ON s.chunk_id=c.source_id
                ORDER BY s.repo,s.path,s.nkey,c.distance,c.chunk_id
            )
            SELECT c.nkey,c.repo,c.commit_sha,c.path,c.start_line,c.end_line,c.content,c.layer,
                b.distance,s.content,s.generator_model,s.prompt_version,c.chunk_id
            FROM best b JOIN kb_chunk c ON c.chunk_id=b.source_id
            LEFT JOIN LATERAL (
                SELECT content,generator_model,prompt_version FROM kb_chunk
                WHERE %(summaries)s AND layer=2 AND is_current AND parent_id=c.chunk_id
                ORDER BY generated_at DESC NULLS LAST,chunk_id LIMIT 1
            ) s ON true
            ORDER BY b.distance,c.chunk_id LIMIT %(k)s
        """
            ).format(model=sql.Literal(model)),
            {
                "vector": str(vector),
                "repo": repo,
                "types": validate_source_types(source_types),
                "k": limit,
                # Headroom so collapsing sibling parts and summaries still fills k results.
                "candidates": limit * 4,
                "summaries": config.search.include_summaries,
            },
        ).fetchall()
    return render_hits(results, distance=True)

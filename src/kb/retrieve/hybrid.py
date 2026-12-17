"""Vector and keyword candidate lists fused with RRF in one reader-role SQL statement."""

import psycopg
from psycopg import sql

from kb.config import Config
from kb.embed.vectors import normalize_embeddings
from kb.models import SearchHit
from kb.providers import create_embedder, create_reranker
from kb.retrieve.keywords import keyword_query
from kb.retrieve.results import render_hits
from kb.retrieve.vector import PINNED_VENDOR, search_vector, validate_source_types


def _search_candidates(
    config: Config,
    query: str,
    *,
    groups: list[str],
    mode="hybrid",
    repo: str | None = None,
    k: int | None = None,
    embedder=None,
    source_types: list[str] | None = None,
) -> list[SearchHit]:
    if mode not in {"hybrid", "vector", "keyword"}:
        raise ValueError("Unknown retrieval mode")
    source_types = validate_source_types(source_types)
    if mode == "vector":
        return search_vector(
            config,
            query,
            groups=groups,
            repo=repo,
            k=k,
            embedder=embedder,
            source_types=source_types,
        )
    limit = config.search.final_k if k is None else k
    if not query.strip() or not 1 <= limit <= 100:
        raise ValueError("Search requires a question and k between 1 and 100")
    if not groups or any(not group.strip() or "," in group for group in groups):
        raise ValueError("Search requires explicit valid ACL groups")
    keywords, symbols = keyword_query(query)
    if mode == "keyword" and not keywords and not symbols:
        return []
    vector = None
    if mode == "hybrid":
        owned = embedder is None
        embedder = embedder or create_embedder(config)
        try:
            vector = normalize_embeddings([embedder.embed_query(query)], count=1, dims=1024)[0]
        finally:
            if owned:
                embedder.close()
    model = config.embed.active
    if model not in config.embed.models:
        raise ValueError("Unconfigured embedding model")
    lexical_always = mode == "keyword" or config.search.keyword_gate == "always"
    with psycopg.connect(config.reader_db_url, connect_timeout=20) as conn:
        conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
        conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
        conn.execute("SET LOCAL hnsw.ef_search = 100")
        rows = conn.execute(
            sql.SQL(
                """
            WITH query AS (
                SELECT CASE WHEN %(keywords)s='' THEN NULL::tsquery
                    ELSE to_tsquery('simple',%(keywords)s) END AS q
            ), vector_raw AS (
                SELECT COALESCE(p.chunk_id,c.chunk_id) AS source_id,
                    c.chunk_id AS origin_id,
                    e.embedding <=> %(vector)s::halfvec(1024) AS distance
                FROM kb_embedding e JOIN kb_chunk c ON c.chunk_id=e.chunk_id
                LEFT JOIN kb_chunk p ON c.layer=2 AND p.chunk_id=c.parent_id AND p.is_current
                WHERE %(use_vector)s AND e.embed_model={model} AND e.is_current
                    AND c.is_current AND e.content_hash=c.content_hash
                    AND (%(summaries)s OR c.layer<>2)
                    AND (c.layer<>2 OR p.chunk_id IS NOT NULL)
                    AND (%(repo)s::text IS NULL OR c.repo=%(repo)s)
                    AND (%(types)s::text[] IS NULL OR c.source_type=ANY(%(types)s))
            """
                + PINNED_VENDOR
                + """
                ORDER BY e.embedding <=> %(vector)s::halfvec(1024) LIMIT %(kv_raw)s
            ), vector_dedup AS (
                SELECT DISTINCT ON (s.repo,s.path,s.nkey)
                    vr.source_id,vr.origin_id,vr.distance,s.repo,s.path,s.nkey
                FROM vector_raw vr JOIN kb_chunk s ON s.chunk_id=vr.source_id
                ORDER BY s.repo,s.path,s.nkey,vr.distance,vr.origin_id
            ), vector_top AS (
                SELECT source_id,origin_id,repo,path,nkey,distance FROM vector_dedup
                ORDER BY distance,source_id LIMIT %(kv)s
            ), v AS (
                SELECT source_id,origin_id,repo,path,nkey,
                    row_number() OVER (ORDER BY distance,source_id) AS r,0 AS channel
                FROM vector_top
            ), lexical AS (
                SELECT c.chunk_id,
                    COALESCE(p.chunk_id,c.chunk_id) AS source_id,
                    COALESCE(ts_rank_cd(c.tsv,query.q,2),0) AS text_rank,
                    COALESCE(boost.symbol_rank,0) AS symbol_rank,
                    COALESCE(c.tsv @@ query.q, false) AS matches
                FROM kb_chunk c CROSS JOIN query
                LEFT JOIN kb_chunk p ON c.layer=2 AND p.chunk_id=c.parent_id AND p.is_current
                LEFT JOIN LATERAL (
                    SELECT max(CASE
                        WHEN lower(replace(split_part(c.symbol,'(',1),'#','.'))=i.token
                          OR right(lower(replace(split_part(c.symbol,'(',1),'#','.')),
                              length(i.token)+1)='.'||i.token THEN 1.0
                        WHEN word_similarity(i.token,c.symbol)>=0.6 THEN 0.5
                        ELSE 0 END) AS symbol_rank
                    FROM unnest(%(symbols)s::text[]) AS i(token)
                ) boost ON cardinality(%(symbols)s::text[])>0
                WHERE (%(lexical_always)s OR cardinality(%(symbols)s::text[])>0)
                    AND c.is_current AND (%(repo)s::text IS NULL OR c.repo=%(repo)s)
                    AND (%(summaries)s OR c.layer<>2)
                    AND (c.layer<>2 OR p.chunk_id IS NOT NULL)
                    AND (%(types)s::text[] IS NULL OR c.source_type=ANY(%(types)s))
                    AND ((query.q IS NOT NULL AND c.tsv @@ query.q)
                         OR (cardinality(%(symbols)s::text[])>0 AND c.symbol IS NOT NULL))
            """
                + PINNED_VENDOR
                + """
            ), keyword_candidates AS (
                SELECT chunk_id AS origin_id,source_id,symbol_rank,text_rank FROM lexical
                WHERE matches OR symbol_rank>0
            ), gated_raw AS (
                SELECT * FROM keyword_candidates
                WHERE %(lexical_always)s OR EXISTS (
                    SELECT FROM lexical WHERE symbol_rank=1.0)
                ORDER BY symbol_rank DESC,text_rank DESC,origin_id LIMIT %(kk_raw)s
            ), keyword_dedup AS (
                SELECT DISTINCT ON (s.repo,s.path,s.nkey)
                    gr.source_id,gr.origin_id,gr.symbol_rank,gr.text_rank,s.repo,s.path,s.nkey
                FROM gated_raw gr JOIN kb_chunk s ON s.chunk_id=gr.source_id
                ORDER BY s.repo,s.path,s.nkey,gr.symbol_rank DESC,gr.text_rank DESC,gr.origin_id
            ), keyword_top AS (
                SELECT source_id,origin_id,repo,path,nkey,symbol_rank,text_rank
                FROM keyword_dedup
                ORDER BY symbol_rank DESC,text_rank DESC,source_id LIMIT %(kk)s
            ), k AS (
                SELECT source_id,origin_id,repo,path,nkey,row_number() OVER (
                    ORDER BY symbol_rank DESC,text_rank DESC,source_id) AS r,1 AS channel
                FROM keyword_top
            ), fused AS (
                SELECT (array_agg(source_id ORDER BY r,channel,source_id))[1] AS source_id,
                    sum((CASE WHEN channel=1 THEN %(kw)s::numeric ELSE 1.0 END)
                        /(%(rrf)s+r)) AS score,
                    (array_agg(origin_id ORDER BY r,channel,source_id))[1] AS origin_id
                FROM (SELECT * FROM v UNION ALL SELECT * FROM k) lists
                GROUP BY repo,path,nkey
            )
            SELECT c.nkey,c.repo,c.commit_sha,c.path,c.start_line,c.end_line,
                c.content,c.layer,f.score,s.content,s.generator_model,s.prompt_version,c.chunk_id
            FROM fused f JOIN kb_chunk c ON c.chunk_id=f.source_id
            LEFT JOIN LATERAL (
                SELECT content,generator_model,prompt_version FROM kb_chunk
                WHERE %(summaries)s AND layer=2 AND is_current AND parent_id=c.chunk_id
                ORDER BY generated_at DESC NULLS LAST,chunk_id LIMIT 1
            ) s ON true
            ORDER BY f.score DESC,c.chunk_id LIMIT %(k)s
        """
            ).format(model=sql.Literal(model)),
            {
                "keywords": keywords,
                "summaries": config.search.include_summaries,
                "lexical_always": lexical_always,
                "symbols": symbols,
                "use_vector": mode == "hybrid",
                "vector": str(vector) if vector is not None else None,
                "repo": repo,
                "types": source_types,
                "kv": config.search.k_vector,
                "kv_raw": max(config.search.k_vector * 4, limit * 4),
                "kk": config.search.k_keyword,
                "kk_raw": max(config.search.k_keyword * 4, limit * 4),
                "rrf": config.search.rrf_k,
                "kw": config.search.keyword_weight if mode == "hybrid" else 1.0,
                "k": limit,
            },
        ).fetchall()
    return render_hits(rows)


def search_code(
    config,
    query,
    *,
    groups,
    mode="hybrid",
    repo=None,
    k=None,
    embedder=None,
    reranker=None,
    source_types=None,
):
    limit = config.search.final_k if k is None else k
    if not 1 <= limit <= 100:
        raise ValueError("Search requires k between 1 and 100")
    candidates = _search_candidates(
        config,
        query,
        groups=groups,
        mode=mode,
        repo=repo,
        k=max(limit, config.rerank.top_n) if config.rerank.enabled else limit,
        embedder=embedder,
        source_types=source_types,
    )
    if config.rerank.enabled:
        if reranker is None:
            reranker = create_reranker(config)
        candidates = reranker.rerank(query, candidates)
    return candidates[:limit]

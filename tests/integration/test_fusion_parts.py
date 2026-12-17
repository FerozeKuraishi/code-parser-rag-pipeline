"""Sibling parts of one artifact reinforce once per channel (local worker, reviewed)."""

import psycopg
import pytest
import test_hybrid

from kb.retrieve.hybrid import search_code

pytestmark = pytest.mark.integration

search_db = test_hybrid.search_db

AXIS = [0.0, 0.0, 1.0] + [0.0] * 1021


class AxisVector:
    def embed_query(self, query):
        return AXIS


def add_part(cfg, chunk_id, part, start, end, text, vector, path="api.yaml", current=True):
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            """INSERT INTO kb_chunk
            (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,part,
             start_line,end_line,acl_groups,content,embed_text,lexical_text,content_hash,
             chunker_version,is_current)
            VALUES (%s,%s,'api','operation',1,'fixture',%s,'abc','GET /fusion',%s,%s,%s,
                    ARRAY['public'],%s,%s,%s,decode('0a','hex'),1,%s)""",
            (chunk_id, "api:GET /fusion", path, part, start, end, text, text, text, current),
        )
        conn.execute(
            """INSERT INTO kb_embedding (chunk_id,embed_model,content_hash,acl_groups,embedding)
            VALUES (%s,%s,decode('0a','hex'),ARRAY['public'],%s::halfvec(1024))""",
            (chunk_id, cfg.embed.active, str(vector)),
        )


@pytest.fixture
def fusion_db(search_db):
    search_db.search.keyword_gate = "always"
    add_part(search_db, "fu1", 1, 10, 19, "list ledger entries for an account", AXIS)
    add_part(
        search_db,
        "fu2",
        2,
        20,
        29,
        "zebrafish quota response schema",
        [0.0, 0.0, 0.6, 0.8] + [0.0] * 1020,
    )
    return search_db


QUERY = "zebrafish quota"


def test_each_channel_picks_a_different_part(fusion_db):
    cfg = fusion_db
    vector_embedder = AxisVector()
    vector_hits = search_code(
        cfg,
        QUERY,
        mode="vector",
        embedder=vector_embedder,
        k=10,
        source_types=["api"],
        groups=["public"],
    )
    assert vector_hits[0].chunk_id == "fu1"
    keyword_hits = search_code(
        cfg,
        QUERY,
        mode="keyword",
        embedder=vector_embedder,
        k=10,
        source_types=["api"],
        groups=["public"],
    )
    assert [hit.chunk_id for hit in keyword_hits] == ["fu2"]


def test_hybrid_merges_parts_of_one_operation(fusion_db):
    cfg = fusion_db
    vector_embedder = AxisVector()
    hybrid_hits = search_code(
        cfg,
        QUERY,
        mode="hybrid",
        embedder=vector_embedder,
        k=10,
        source_types=["api"],
        groups=["public"],
    )
    assert len([hit for hit in hybrid_hits if hit.nkey == "api:GET /fusion"]) == 1
    for hit in hybrid_hits:
        if hit.nkey == "api:GET /fusion":
            assert hit.score == pytest.approx(2 / (cfg.search.rrf_k + 1))
            assert hit.chunk_id == "fu1"
            assert hit.content == "list ledger entries for an account"
            assert hit.citation.endswith("api.yaml#L10-L19")


def test_same_key_on_different_paths_stays_distinct(fusion_db):
    cfg = fusion_db
    add_part(cfg, "fu3", 1, 1, 9, "zebrafish quota copy", AXIS, path="other.yaml")
    vector_embedder = AxisVector()
    hybrid_hits = search_code(
        cfg,
        QUERY,
        mode="hybrid",
        embedder=vector_embedder,
        k=10,
        source_types=["api"],
        groups=["public"],
    )
    assert len([hit for hit in hybrid_hits if hit.nkey == "api:GET /fusion"]) == 2
    cited = {hit.citation.split(":", 1)[1] for hit in hybrid_hits if hit.nkey == "api:GET /fusion"}
    assert cited == {"api.yaml#L10-L19", "other.yaml#L1-L9"}


def test_unrelated_group_sees_nothing(fusion_db):
    cfg = fusion_db
    vector_embedder = AxisVector()
    hybrid_hits = search_code(
        cfg,
        QUERY,
        mode="hybrid",
        embedder=vector_embedder,
        k=10,
        source_types=["api"],
        groups=["nobody"],
    )
    assert hybrid_hits == []


def test_retired_part_does_not_contribute(fusion_db):
    cfg = fusion_db
    add_part(cfg, "fu4", 3, 30, 39, "zebrafish quota zebrafish quota", AXIS, current=False)
    vector_embedder = AxisVector()
    hybrid_hits = search_code(
        cfg,
        QUERY,
        mode="hybrid",
        embedder=vector_embedder,
        k=10,
        source_types=["api"],
        groups=["public"],
    )
    assert len([hit for hit in hybrid_hits if hit.nkey == "api:GET /fusion"]) == 1
    for hit in hybrid_hits:
        if hit.nkey == "api:GET /fusion":
            assert hit.score == pytest.approx(2 / (cfg.search.rrf_k + 1))
            assert hit.chunk_id == "fu1"


def test_summary_match_resolves_to_its_part_and_merges(fusion_db):
    cfg = fusion_db
    cfg.search.include_summaries = True

    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            """INSERT INTO kb_chunk
            (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,parent_id,
             start_line,end_line,acl_groups,content,embed_text,lexical_text,content_hash,
             chunker_version,generator_model,prompt_version)
            VALUES ('fu2s','summary:fusion','api','summary',2,'fixture','api.yaml','abc',
                    'GET /fusion','fu2',20,29,ARRAY['public'],%s,%s,%s,decode('0b','hex'),1,
                    'test-model','v1')""",
            (
                "zebrafish quota zebrafish quota summary",
                "zebrafish quota zebrafish quota summary",
                "zebrafish quota zebrafish quota summary",
            ),
        )

    results = search_code(
        cfg,
        QUERY,
        groups=["public"],
        mode="hybrid",
        embedder=AxisVector(),
        k=10,
        source_types=["api"],
    )

    assert len(results) == 1
    assert results[0].nkey == "api:GET /fusion"
    assert results[0].score == pytest.approx(2 / (cfg.search.rrf_k + 1))
    assert results[0].chunk_id == "fu1"
    assert results[0].citation.endswith("api.yaml#L10-L19")
    assert all(result.layer != 2 and result.nkey != "summary:fusion" for result in results)

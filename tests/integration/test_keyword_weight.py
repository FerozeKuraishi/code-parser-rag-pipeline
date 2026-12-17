"""Keyword channel weight in hybrid fusion (local worker, reviewed)."""

import psycopg
import pytest
import test_evaluation
import test_fusion_parts
from pydantic import ValidationError

from kb.config import Search
from kb.evaluation.run import BASE_VARIANTS, VARIANTS, run_evaluation
from kb.retrieve.hybrid import search_code

pytestmark = pytest.mark.integration

search_db = test_fusion_parts.search_db
fusion_db = test_fusion_parts.fusion_db
evaluation_fixture = test_evaluation.evaluation_fixture


def hits(cfg, mode, groups=("public",)):
    return search_code(
        cfg,
        test_fusion_parts.QUERY,
        mode=mode,
        embedder=test_fusion_parts.AxisVector(),
        k=10,
        source_types=["api"],
        groups=list(groups),
    )


def add_keyword_only(cfg):
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            """INSERT INTO kb_chunk
            (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,part,
             start_line,end_line,acl_groups,content,embed_text,lexical_text,content_hash,
             chunker_version,is_current)
            VALUES ('kw1','api:GET /keyword','api','operation',1,'fixture','kw.yaml','abc',
                    'GET /keyword',1,1,5,ARRAY['public'],%s,%s,%s,decode('0c','hex'),1,true)""",
            ("zebrafish quota zebrafish quota",) * 3,
        )


def test_weight_scales_only_the_keyword_channel(fusion_db):
    cfg = fusion_db
    cfg.search.keyword_weight = 0.5

    result_hits = hits(cfg, "hybrid")
    fusion_hits = [h for h in result_hits if h.nkey == "api:GET /fusion"]

    assert len(fusion_hits) == 1
    hit = fusion_hits[0]
    assert hit.chunk_id == "fu1"
    assert hit.score == pytest.approx(1.5 / (cfg.search.rrf_k + 1))


def test_keyword_only_hit_is_scaled(fusion_db):
    cfg = fusion_db
    add_keyword_only(cfg)
    cfg.search.keyword_weight = 0.5

    keyword_hits = hits(cfg, "keyword")
    hybrid_hits = hits(cfg, "hybrid")

    kw1_keyword = next(h for h in keyword_hits if h.chunk_id == "kw1")
    kw1_hybrid = next(h for h in hybrid_hits if h.chunk_id == "kw1")

    assert kw1_hybrid.score == pytest.approx(0.5 * kw1_keyword.score)

    kw1_idx = next(i for i, h in enumerate(hybrid_hits) if h.chunk_id == "kw1")
    fusion_idx = next(i for i, h in enumerate(hybrid_hits) if h.nkey == "api:GET /fusion")

    assert kw1_idx > fusion_idx


def test_keyword_mode_ignores_the_weight(fusion_db):
    cfg = fusion_db
    cfg.search.keyword_weight = 0.5

    result_hits = hits(cfg, "keyword")

    assert [h.chunk_id for h in result_hits] == ["fu2"]
    assert result_hits[0].score == pytest.approx(1 / (cfg.search.rrf_k + 1))


def test_default_weight_keeps_equal_channels(fusion_db):
    cfg = fusion_db

    assert Search().keyword_weight == 1.0

    result_hits = hits(cfg, "hybrid")
    fusion_hits = [h for h in result_hits if h.nkey == "api:GET /fusion"]

    assert len(fusion_hits) == 1
    assert fusion_hits[0].score == pytest.approx(2 / (cfg.search.rrf_k + 1))


def test_weighted_search_still_filters_groups(fusion_db):
    cfg = fusion_db
    cfg.search.keyword_weight = 0.5

    result_hits = hits(cfg, "hybrid", ("nobody",))

    assert result_hits == []


@pytest.mark.parametrize("bad", [0, -0.5, 1.5])
def test_weight_must_be_in_range(bad):
    with pytest.raises(ValidationError):
        Search(keyword_weight=bad)

    valid = Search(keyword_weight=0.5)
    assert valid.keyword_weight == 0.5


def test_weighted_variant_is_opt_in(evaluation_fixture):
    cfg, golden, _ = evaluation_fixture

    assert "ast-hybrid-weighted" in VARIANTS
    assert "ast-hybrid-weighted" not in BASE_VARIANTS

    run_evaluation(cfg, variant="ast-hybrid-weighted", golden=golden, groups=["public"])

    with psycopg.connect(cfg.db_url) as conn:
        row = conn.execute(
            "SELECT variant, config FROM kb_eval_run ORDER BY id DESC LIMIT 1"
        ).fetchone()

    assert row[0] == "ast-hybrid-weighted"
    assert row[1]["search"]["keyword_weight"] == 0.5
    assert row[1]["search"]["keyword_gate"] == "always"

    assert cfg.search.keyword_weight == 1.0


def test_other_variants_pin_equal_weight(evaluation_fixture):
    cfg, golden, _ = evaluation_fixture

    cfg.search.keyword_weight = 0.5

    run_evaluation(cfg, variant="ast-hybrid", golden=golden, groups=["public"])

    with psycopg.connect(cfg.db_url) as conn:
        row = conn.execute(
            "SELECT variant, config FROM kb_eval_run ORDER BY id DESC LIMIT 1"
        ).fetchone()

    assert row[1]["search"]["keyword_weight"] == 1.0

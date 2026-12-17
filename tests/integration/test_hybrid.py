import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from kb.config import load_config
from kb.retrieve.hybrid import search_code

pytestmark = pytest.mark.integration


class QueryVector:
    def embed_query(self, query):
        return [1.0] + [0.0] * 1023


@pytest.fixture
def search_db(initialized_db):
    from pathlib import Path

    url, _ = initialized_db
    cfg = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    cfg.db_url = url
    cfg.reader_db_url = make_conninfo(url, user="kb_reader", password="kb_reader")
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,acl_groups) VALUES ('fixture','test',ARRAY['public'])"
        )
        for cid, symbol, text, group, vector, current in (
            ("a", "p.Foo#calculateSettlement()", "return amount;", "public", [0.0, 1.0], True),
            (
                "b",
                "p.Other#explain()",
                "calculate settlement payment " * 20,
                "public",
                [1.0, 0.0],
                True,
            ),
            (
                "c",
                "secret.Hidden#calculateSettlement()",
                "calculate settlement",
                "private",
                [1.0, 0.0],
                True,
            ),
            (
                "d",
                "p.Retired#calculateSettlement()",
                "calculate settlement",
                "public",
                [1.0, 0.0],
                False,
            ),
        ):
            conn.execute(
                """INSERT INTO kb_chunk
                (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,
                 start_line,end_line,acl_groups,content,embed_text,lexical_text,content_hash,
                 chunker_version,is_current)
                VALUES (%s,%s,'code','method',1,'fixture','A.java','abc',%s,1,2,%s,%s,%s,%s,
                        decode('01','hex'),1,%s)
            """,
                (cid, "java:" + symbol, symbol, [group], text, text, text, current),
            )
            conn.execute(
                """INSERT INTO kb_embedding
                (chunk_id,embed_model,content_hash,acl_groups,embedding)
                VALUES (%s,%s,decode('01','hex'),%s,%s::halfvec(1024))
            """,
                (cid, cfg.embed.active, [group], str(vector + [0.0] * 1022)),
            )
    return cfg


def test_keyword_exact_symbol_precedes_frequent_plain_text_and_needs_no_model(search_db):
    class NoModel:
        def embed_query(self, query):
            raise AssertionError("Keyword search called a model")

    hits = search_code(
        search_db, "calculateSettlement", groups=["public"], mode="keyword", embedder=NoModel()
    )
    assert hits[0].nkey == "java:p.Foo#calculateSettlement()"
    assert len(hits) == 2


@pytest.mark.parametrize("mode", ["keyword", "hybrid", "vector"])
def test_all_modes_deny_other_groups_and_retired_rows(search_db, mode):
    hits = search_code(
        search_db, "calculateSettlement", groups=["public"], mode=mode, embedder=QueryVector()
    )
    assert {hit.nkey for hit in hits} <= {
        "java:p.Foo#calculateSettlement()",
        "java:p.Other#explain()",
    }
    assert (
        search_code(
            search_db, "calculateSettlement", groups=["none"], mode=mode, embedder=QueryVector()
        )
        == []
    )


def test_symbol_gate_preserves_vector_order_for_plain_language(search_db):
    search_db.search.keyword_gate = "exact_symbol"

    class SemanticVector:
        def embed_query(self, query):
            return [0.0, 1.0] + [0.0] * 1022

    vector = search_code(
        search_db,
        "calculate settlement",
        groups=["public"],
        mode="vector",
        embedder=SemanticVector(),
    )
    hybrid = search_code(
        search_db,
        "calculate settlement",
        groups=["public"],
        mode="hybrid",
        embedder=SemanticVector(),
    )
    assert [hit.nkey for hit in hybrid] == [hit.nkey for hit in vector]


@pytest.mark.parametrize("mode", ["keyword", "hybrid", "vector"])
def test_split_parts_collapse_to_one_result_per_artifact(search_db, mode):
    operation = "api:GET /settlements"
    with psycopg.connect(search_db.db_url) as conn:
        for part in (1, 2, 3):
            text = "calculate settlement operation schema " * part
            conn.execute(
                """INSERT INTO kb_chunk
                (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,part,
                 start_line,end_line,acl_groups,content,embed_text,lexical_text,content_hash,
                 chunker_version)
                VALUES (%s,%s,'api','operation',1,'fixture','api.yaml','abc','GET /settlements',
                        %s,4,40,ARRAY['public'],%s,%s,%s,decode('02','hex'),1)
            """,
                (f"op{part}", operation, part, text, text, text),
            )
            conn.execute(
                """INSERT INTO kb_embedding
                (chunk_id,embed_model,content_hash,acl_groups,embedding)
                VALUES (%s,%s,decode('02','hex'),ARRAY['public'],%s::halfvec(1024))
            """,
                (f"op{part}", search_db.embed.active, str([1.0, 0.0] + [0.0] * 1022)),
            )
    hits = search_code(
        search_db, "calculate settlement", groups=["public"], mode=mode, embedder=QueryVector(), k=3
    )
    keys = [hit.nkey for hit in hits]
    assert keys.count(operation) == 1
    assert len(keys) == len(set(keys))
    if mode != "keyword":  # k fills with distinct artifacts rather than sibling parts.
        assert len(keys) == 3


@pytest.mark.parametrize("mode", ["keyword", "hybrid", "vector"])
def test_source_type_filter_applies_in_every_mode(search_db, mode):
    with psycopg.connect(search_db.db_url) as conn:
        conn.execute(
            """INSERT INTO kb_chunk
            (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,
             start_line,end_line,acl_groups,content,embed_text,lexical_text,content_hash,
             chunker_version)
            VALUES ('doc1','doc:fixture:guide.md#Settlement','doc','section',1,'fixture',
                    'guide.md','abc','guide.md#Settlement',1,3,ARRAY['public'],
                    'calculate settlement guide','calculate settlement guide',
                    'calculate settlement guide',decode('05','hex'),1)"""
        )
        conn.execute(
            """INSERT INTO kb_embedding (chunk_id,embed_model,content_hash,acl_groups,embedding)
            VALUES ('doc1',%s,decode('05','hex'),ARRAY['public'],%s::halfvec(1024))""",
            (search_db.embed.active, str([1.0, 0.0] + [0.0] * 1022)),
        )

    def kinds(types):
        hits = search_code(
            search_db,
            "calculate settlement",
            groups=["public"],
            mode=mode,
            embedder=QueryVector(),
            source_types=types,
        )
        return {hit.nkey.split(":", 1)[0] for hit in hits}

    assert kinds(["doc"]) == {"doc"}
    assert kinds(["code"]) == {"java"}
    assert kinds(None) == {"doc", "java"}
    with pytest.raises(ValueError):
        kinds(["secrets"])
    with pytest.raises(ValueError):
        kinds([])


def test_hybrid_collapses_split_parts_before_rrf_candidate_cutoff(search_db):
    search_db.search.keyword_gate = "always"
    search_db.search.k_vector = 2
    search_db.search.k_keyword = 2
    operation = "api:GET /many-parts"
    with psycopg.connect(search_db.db_url) as conn:
        for part in range(1, 6):
            text = "calculate settlement payment detail " * (6 - part)
            conn.execute(
                """INSERT INTO kb_chunk
                (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,part,
                 start_line,end_line,acl_groups,content,embed_text,lexical_text,content_hash,
                 chunker_version)
                VALUES (%s,%s,'api','operation',1,'fixture','api.yaml','abc','GET /many-parts',
                        %s,1,10,ARRAY['public'],%s,%s,%s,decode('09','hex'),1)""",
                (f"mp{part}", operation, part, text, text, text),
            )
            conn.execute(
                """INSERT INTO kb_embedding
                (chunk_id,embed_model,content_hash,acl_groups,embedding)
                VALUES (%s,%s,decode('09','hex'),ARRAY['public'],%s::halfvec(1024))""",
                (f"mp{part}", search_db.embed.active, str([1.0, 0.0] + [0.0] * 1022)),
            )
    hits = search_code(
        search_db,
        "calculate settlement",
        groups=["public"],
        mode="hybrid",
        embedder=QueryVector(),
        k=2,
    )
    # Without pre-RRF part collapsing, mp1..mp5 would fill all k_vector=2 and k_keyword=2 slots,
    # starving java:p.Other#explain() and returning only 1 distinct artifact instead of 2.
    assert len(hits) == 2
    assert len({h.nkey for h in hits}) == 2

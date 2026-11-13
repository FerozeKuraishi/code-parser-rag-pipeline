import json
from pathlib import Path

import psycopg
import pytest
import yaml
from psycopg.conninfo import make_conninfo

from kb.config import load_config
from kb.evaluation.run import run_evaluation
from kb.models import SearchHit
from kb.policy import publication_key, source_policy
from kb.store.fs import FSObjectStore

pytestmark = pytest.mark.integration


@pytest.fixture
def evaluation_fixture(initialized_db, tmp_path, monkeypatch):
    url, _ = initialized_db
    cfg = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    cfg.db_url = url
    cfg.reader_db_url = make_conninfo(url, user="kb_reader", password="kb_reader")
    cfg.store.root = tmp_path / "data"
    golden = tmp_path / "golden.yaml"
    golden.write_text(
        yaml.safe_dump(
            [
                {
                    "id": "q1",
                    "type": "find_code",
                    "repo": "fixture",
                    "question": "Question?",
                    "expect_any": ["java:A#f()"],
                }
            ]
        )
    )
    lock = tmp_path / "corpus-lock.yaml"
    lock.write_text("fixture: abc\n")
    FSObjectStore(cfg.store.root).write_json(publication_key("fixture", "abc"), source_policy(cfg))
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,acl_groups,last_indexed_sha) "
            "VALUES ('fixture','public',ARRAY['public'],'abc')"
        )
        conn.execute("""INSERT INTO kb_chunk
            (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,acl_groups,
             content,embed_text,lexical_text,content_hash,chunker_version)
            VALUES ('one','java:A#f()','code','method',1,'fixture','A.java','abc',ARRAY['public'],
                    'source','source','source',decode('01','hex'),1)
        """)

    class NoNetwork:
        def __init__(self, config):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def embed_query(self, query):
            return [1.0] + [0.0] * 1023

    monkeypatch.setattr("kb.evaluation.run.OllamaEmbedder", NoNetwork)
    monkeypatch.setattr(
        "kb.evaluation.run.search_code",
        lambda *args, **kwargs: [
            SearchHit(
                nkey="java:A#f()",
                citation="fixture@abc:A.java#L1-L1",
                content="private-source-body",
                layer=1,
                score=1.0,
            )
        ],
    )
    return cfg, golden, lock


def test_eval_persists_reproducible_metrics_without_credentials_or_source(
    evaluation_fixture, monkeypatch
):
    cfg, golden, _ = evaluation_fixture

    def locked_search(*args, **kwargs):
        with psycopg.connect(cfg.db_url) as conn:
            assert (
                conn.execute("SELECT pg_try_advisory_xact_lock(hashtext('fixture'))").fetchone()[0]
                is False
            )
        return [
            SearchHit(
                nkey="java:A#f()",
                citation="fixture@abc:A.java#L1-L1",
                content="private-source-body",
                layer=1,
                score=1.0,
            )
        ]

    monkeypatch.setattr("kb.evaluation.run.search_code", locked_search)
    reports = run_evaluation(cfg, variant="ast-hybrid", golden=golden, groups=["public"])
    assert reports[0]["recall_at_10"] == reports[0]["mrr"] == 1.0
    with psycopg.connect(cfg.db_url) as conn:
        variant, config = conn.execute("SELECT variant,config FROM kb_eval_run").fetchone()
    assert variant == "ast-hybrid"
    assert len(config["pipeline_sha256"]) == 64
    assert config["corpus_locked"] is True
    assert config["index"]["chunks"] == 1
    assert (
        config["embed"]["query_instruction"] == cfg.embed.models[cfg.embed.active].query_instruction
    )
    assert "db_url" not in config and "reader_db_url" not in config
    output = (cfg.store.root / f"eval/{reports[0]['id']}/ast-hybrid.json").read_text()
    assert cfg.db_url not in output
    assert "private-source-body" not in output
    assert json.loads(output)["questions"][0]["id"] == "q1"


def test_changed_corpus_or_inaccessible_labels_fail_before_inference(
    evaluation_fixture, monkeypatch
):
    cfg, golden, lock = evaluation_fixture

    def forbidden(*args, **kwargs):
        raise AssertionError("Validation failure reached inference")

    monkeypatch.setattr("kb.evaluation.run.OllamaEmbedder", forbidden)
    with pytest.raises(ValueError, match="unavailable"):
        run_evaluation(cfg, variant="ast-hybrid", golden=golden, groups=["other"])
    lock.write_text("fixture: changed\n")
    with pytest.raises(ValueError, match="commits differ"):
        run_evaluation(cfg, variant="ast-hybrid", golden=golden, groups=["public"])

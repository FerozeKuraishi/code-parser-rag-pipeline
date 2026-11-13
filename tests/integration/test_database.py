from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
import pytest

from kb.db import MigrationError, migrate

pytestmark = pytest.mark.integration
MIGRATIONS = Path(__file__).parents[2] / "sql"
COUNT = len(list(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")))


def test_initialization_is_repeatable_and_all_tables_exist(initialized_db):
    url, _ = initialized_db
    assert migrate(url, MIGRATIONS) == []
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM kb_schema_migration").fetchone()[0] == COUNT
        for table in ("repo", "file", "chunk", "embedding", "edge", "citation", "job", "eval_run"):
            assert conn.execute("SELECT to_regclass(%s)", (f"kb_{table}",)).fetchone()[0]
        assert conn.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()


def test_concurrent_initialization_serializes(isolated_db):
    url, _ = isolated_db
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: migrate(url, MIGRATIONS), range(2)))
    assert sorted(map(len, results)) == [0, COUNT]


def test_migration_failure_rolls_back_everything(isolated_db, tmp_path):
    url, _ = isolated_db
    (tmp_path / "001_good.sql").write_text("CREATE TABLE atomic_probe(id int);")
    (tmp_path / "002_bad.sql").write_text("THIS IS INVALID SQL;")
    with pytest.raises(psycopg.Error):
        migrate(url, tmp_path)
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT to_regclass('atomic_probe')").fetchone()[0] is None
        assert conn.execute("SELECT to_regclass('kb_schema_migration')").fetchone()[0] is None


def test_changed_or_missing_applied_migration_is_rejected(initialized_db, tmp_path):
    url, _ = initialized_db
    for path in MIGRATIONS.glob("*.sql"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "001_schema.sql").write_text("-- tampered migration")
    with pytest.raises(MigrationError, match="changed or is missing"):
        migrate(url, tmp_path)
    (tmp_path / "001_schema.sql").unlink()
    with pytest.raises(MigrationError, match="changed or is missing"):
        migrate(url, tmp_path)


def insert_chunk_and_embedding(url):
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,acl_groups) VALUES ('private','fixture',ARRAY['team'])"
        )
        conn.execute("""
            INSERT INTO kb_chunk (
                chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,
                acl_groups,content,embed_text,lexical_text,content_hash,chunker_version
            ) VALUES ('c1','java:Example#test()','code','method',1,'private','Example.java',
                'abc',ARRAY['team'],'source','header source','example test',decode('01','hex'),1)
        """)
        conn.execute(
            """
            INSERT INTO kb_embedding (chunk_id,embed_model,content_hash,acl_groups,embedding)
            VALUES ('c1','test',decode('01','hex'),ARRAY['team'],%s::halfvec(1024))
        """,
            ("[" + ",".join(["0.1"] * 1024) + "]",),
        )


def test_reader_rls_denies_unset_empty_and_other_groups(initialized_db):
    url, _ = initialized_db
    insert_chunk_and_embedding(url)
    # Connect as the actual non-owner, not SET ROLE on the superuser connection.
    from psycopg.conninfo import make_conninfo

    reader = make_conninfo(url, user="kb_reader", password="kb_reader")
    with psycopg.connect(reader) as conn:
        assert not conn.execute(
            "SELECT rolsuper FROM pg_roles WHERE rolname=current_user"
        ).fetchone()[0]
        for group, expected in ((None, 0), ("", 0), ("public", 0), ("team", 1)):
            if group is not None:
                conn.execute("SELECT set_config('kb.groups', %s, true)", (group,))
            for table in ("kb_chunk", "kb_embedding"):
                from psycopg import sql

                count = conn.execute(
                    sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
                )
                assert count.fetchone()[0] == expected
    with psycopg.connect(reader) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE kb_chunk SET content='overwrite'")
    with psycopg.connect(reader) as conn:
        assert conn.execute("SELECT count(*) FROM kb_chunk").fetchone()[0] == 0


def test_embedding_cascades_with_chunk_delete(initialized_db):
    url, _ = initialized_db
    insert_chunk_and_embedding(url)
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM kb_embedding").fetchone()[0] == 1
        conn.execute("DELETE FROM kb_chunk WHERE chunk_id='c1'")
        assert conn.execute("SELECT count(*) FROM kb_embedding").fetchone()[0] == 0

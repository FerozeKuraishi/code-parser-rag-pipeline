import os
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from kb.db import migrate


@pytest.fixture
def isolated_db():
    url = os.environ.get("KB_TEST_DB_URL")
    if not url:
        pytest.skip("Set KB_TEST_DB_URL and KB_ALLOW_TEST_DB=1 for disposable DB tests")
    if os.environ.get("KB_ALLOW_TEST_DB") != "1":
        pytest.fail("Explicit KB_ALLOW_TEST_DB=1 required")
    info = conninfo_to_dict(url)
    if not info.get("dbname", "").endswith("_test"):
        pytest.fail("Integration database name must end with _test")
    schema = "kb_test_" + uuid.uuid4().hex
    with psycopg.connect(url, autocommit=True, connect_timeout=20) as conn:
        # Extensions belong in public, independent of each isolated schema's lifetime.
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public")
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    scoped_url = make_conninfo(url, options=f"-csearch_path={schema},public")
    try:
        yield scoped_url, schema
    finally:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture
def initialized_db(isolated_db):
    url, schema = isolated_db
    migrate(url, Path(__file__).parents[2] / "sql")
    with psycopg.connect(url) as conn:
        conn.execute(
            sql.SQL("GRANT USAGE ON SCHEMA {} TO kb_reader").format(sql.Identifier(schema))
        )
    return url, schema

"""Checksum-verified SQL migrations, serialized across concurrent CLI invocations."""

import hashlib
from pathlib import Path

import psycopg

MIGRATION_LOCK = 631727159


class MigrationError(RuntimeError):
    """A migration could not be safely applied."""


def migrate(db_url: str, directory: Path) -> list[str]:
    paths = sorted(directory.glob("[0-9][0-9][0-9]_*.sql"))
    if not paths:
        raise MigrationError("No SQL migrations found; run from the project checkout.")
    migrations = {path.name: path.read_bytes() for path in paths}
    applied = []
    # One transaction for the complete set, including migration bookkeeping.
    with psycopg.connect(db_url, connect_timeout=20) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
        conn.execute("""
            CREATE TABLE IF NOT EXISTS kb_schema_migration (
                name text PRIMARY KEY,
                sha256 text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
        """)
        existing = dict(conn.execute("SELECT name, sha256 FROM kb_schema_migration").fetchall())
        for name, checksum in existing.items():
            if name not in migrations or hashlib.sha256(migrations[name]).hexdigest() != checksum:
                raise MigrationError(f"Applied migration changed or is missing: {name}")
        for name, data in migrations.items():
            if name in existing:
                continue
            conn.execute(data.decode("utf-8"), prepare=False)
            conn.execute(
                "INSERT INTO kb_schema_migration (name, sha256) VALUES (%s, %s)",
                (name, hashlib.sha256(data).hexdigest()),
            )
            applied.append(name)
    return applied

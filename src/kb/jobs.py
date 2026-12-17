"""Postgres job queue with crash-recoverable per-repo session ownership.

Claim transactions commit before pipeline/model work. A live session advisory lock
is the lease: crashed workers release it automatically; the next worker can reclaim
the running row without an arbitrary timeout. File locks also serialize direct CLI work.
"""

from dataclasses import asdict, dataclass, field, is_dataclass
from typing import Protocol

import psycopg
from psycopg.rows import dict_row

KINDS = {"ingest", "enrich", "sync", "reconcile"}


@dataclass
class Claim:
    id: int
    repo: str
    kind: str
    attempts: int
    connection: object = field(repr=False)

    def close(self):
        self.connection.close()  # Closing the lease session releases its advisory lock.


class JobQueue(Protocol):
    def enqueue(self, repo: str, kind: str) -> int: ...
    def claim(self, job_id: int | None = None) -> Claim | None: ...


class PostgresJobQueue:
    def __init__(self, db_url: str, *, max_attempts: int = 3, retry_delay_seconds: float = 0.0):
        self.db_url = db_url
        self.max_attempts = max_attempts
        self.retry_delay_seconds = max(0.0, float(retry_delay_seconds))

    def enqueue(self, repo: str, kind: str) -> int:
        if kind not in KINDS and not (
            kind.startswith("reembed:") and kind.removeprefix("reembed:")
        ):
            raise ValueError("Unsupported job kind")
        with psycopg.connect(self.db_url, connect_timeout=20) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("kb-enqueue:" + repo,))
            if conn.execute("SELECT 1 FROM kb_repo WHERE repo=%s", (repo,)).fetchone() is None:
                raise ValueError("Repository is not registered")
            queued = conn.execute(
                """SELECT id FROM kb_job
                WHERE repo=%s AND kind=%s AND status='queued' ORDER BY id LIMIT 1""",
                (repo, kind),
            ).fetchone()
            if queued:
                return queued[0]
            return conn.execute(
                "INSERT INTO kb_job(repo,kind) VALUES (%s,%s) RETURNING id", (repo, kind)
            ).fetchone()[0]

    def claim(self, job_id: int | None = None) -> Claim | None:
        conn = psycopg.connect(self.db_url, connect_timeout=20, row_factory=dict_row)
        try:
            rows = conn.execute(
                """SELECT id,repo,kind,attempts FROM kb_job
                WHERE (status='running' OR (status='queued' AND next_run_at<=now()))
                  AND (%s::bigint IS NULL OR id=%s)
                ORDER BY created_at,id LIMIT 50 FOR UPDATE SKIP LOCKED""",
                (job_id, job_id),
            ).fetchall()
            for row in rows:
                key = "kb-job:" + row["repo"]
                acquired = conn.execute(
                    "SELECT pg_try_advisory_lock(hashtext(%s))", (key,)
                ).fetchone()
                if not acquired["pg_try_advisory_lock"]:
                    continue
                if row["attempts"] >= self.max_attempts:
                    conn.execute(
                        """UPDATE kb_job SET status='failed',finished_at=now(),
                        error='WorkerLostAfterMaxAttempts' WHERE id=%s""",
                        (row["id"],),
                    )
                    conn.execute("SELECT pg_advisory_unlock(hashtext(%s))", (key,))
                    continue
                conn.execute(
                    """UPDATE kb_job SET status='running',attempts=attempts+1,
                    started_at=now(),finished_at=NULL,error=NULL WHERE id=%s""",
                    (row["id"],),
                )
                conn.commit()
                return Claim(row["id"], row["repo"], row["kind"], row["attempts"] + 1, conn)
            conn.commit()
            conn.close()
            return None
        except BaseException:
            conn.close()
            raise

    def complete(self, claim: Claim, *, error: str | None = None) -> str:
        status = (
            "succeeded"
            if error is None
            else ("queued" if claim.attempts < self.max_attempts else "failed")
        )
        if status == "queued" and self.retry_delay_seconds > 0:
            delay = self.retry_delay_seconds * (2 ** max(0, claim.attempts - 1))
            claim.connection.execute(
                """UPDATE kb_job SET status=%s,error=%s,finished_at=NULL,
                next_run_at=now()+make_interval(secs => %s) WHERE id=%s""",
                (status, error, delay, claim.id),
            )
        else:
            claim.connection.execute(
                """UPDATE kb_job SET status=%s,error=%s,
                finished_at=CASE WHEN %s='queued' THEN NULL ELSE now() END WHERE id=%s""",
                (status, error, status, claim.id),
            )
        claim.connection.commit()
        return status


def run_one(queue: PostgresJobQueue, handlers: dict, *, job_id: int | None = None):
    claim = queue.claim(job_id)
    if claim is None:
        return None
    try:
        try:
            result = handlers[claim.kind](claim.repo)
        except Exception as exc:
            error = type(exc).__name__  # Exception messages may contain source or credentials.
            status = queue.complete(claim, error=error)
            return {
                "id": claim.id,
                "repo": claim.repo,
                "kind": claim.kind,
                "status": status,
                "error": error,
            }
        status = queue.complete(claim)
        return {
            "id": claim.id,
            "repo": claim.repo,
            "kind": claim.kind,
            "status": status,
            "result": asdict(result) if is_dataclass(result) else result,
        }
    finally:
        claim.close()

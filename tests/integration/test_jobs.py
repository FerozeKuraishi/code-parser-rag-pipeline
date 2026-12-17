from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from psycopg.pq import TransactionStatus

from kb.jobs import PostgresJobQueue, run_one

pytestmark = pytest.mark.integration


@pytest.fixture
def queue(initialized_db):
    url, _ = initialized_db
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO kb_repo(repo,url,acl_groups) VALUES "
            "('one','fixture',ARRAY['public']),('two','fixture',ARRAY['public'])"
        )
    return PostgresJobQueue(url)


def test_concurrent_enqueue_deduplicates_pending_jobs(queue):
    with ThreadPoolExecutor(max_workers=4) as workers:
        ids = list(workers.map(lambda _: queue.enqueue("one", "sync"), range(4)))
    assert len(set(ids)) == 1


def test_repo_ownership_commits_claim_and_allows_other_repositories(queue):
    first_id = queue.enqueue("one", "sync")
    second_id = queue.enqueue("two", "sync")
    first = queue.claim(first_id)
    try:
        assert first.connection.info.transaction_status == TransactionStatus.IDLE
        assert queue.claim(first_id) is None
        second = queue.claim()
        try:
            assert second.id == second_id
            queue.complete(second)
        finally:
            second.close()
        queue.complete(first)
    finally:
        first.close()


def test_closed_lease_reclaims_running_job_without_waiting_for_a_timer(queue):
    job_id = queue.enqueue("one", "sync")
    crashed = queue.claim(job_id)
    assert crashed.attempts == 1
    crashed.close()
    recovered = queue.claim(job_id)
    try:
        assert recovered.id == job_id and recovered.attempts == 2
        queue.complete(recovered)
    finally:
        recovered.close()


def test_pending_followup_is_not_lost_while_a_repo_is_running(queue):
    first_id = queue.enqueue("one", "sync")
    first = queue.claim(first_id)
    try:
        followup = queue.enqueue("one", "sync")
        assert followup != first_id
        assert queue.enqueue("one", "sync") == followup
        assert queue.claim(followup) is None
        queue.complete(first)
    finally:
        first.close()
    outcome = run_one(queue, {"sync": lambda repo: {"repo": repo}}, job_id=followup)
    assert outcome["status"] == "succeeded"


def test_retries_are_bounded_and_error_messages_are_not_stored(queue):
    job_id = queue.enqueue("one", "sync")

    def fail(repo):
        raise RuntimeError("postgresql://owner:private-password@localhost/db private-source")

    outcomes = [run_one(queue, {"sync": fail}, job_id=job_id) for _ in range(3)]
    assert [result["status"] for result in outcomes] == ["queued", "queued", "failed"]
    assert queue.claim(job_id) is None
    with psycopg.connect(queue.db_url) as conn:
        attempts, error = conn.execute(
            "SELECT attempts,error FROM kb_job WHERE id=%s", (job_id,)
        ).fetchone()
        assert attempts == 3 and error == "RuntimeError"


def test_process_interruption_leaves_recoverable_running_state(queue):
    job_id = queue.enqueue("one", "sync")

    def interrupt(repo):
        raise SystemExit("Simulated process termination")

    with pytest.raises(SystemExit):
        run_one(queue, {"sync": interrupt}, job_id=job_id)
    outcome = run_one(queue, {"sync": lambda repo: "recovered"}, job_id=job_id)
    assert outcome["status"] == "succeeded" and outcome["result"] == "recovered"


def test_retry_backoff_defers_immediate_reclaim_until_due(initialized_db):
    url, _ = initialized_db
    with psycopg.connect(url) as conn:
        conn.execute("INSERT INTO kb_repo(repo,url,acl_groups) VALUES ('delayed','f',ARRAY['p'])")
    delayed_queue = PostgresJobQueue(url, retry_delay_seconds=30.0)
    job_id = delayed_queue.enqueue("delayed", "sync")

    def fail(_repo):
        raise RuntimeError("transient")

    first = run_one(delayed_queue, {"sync": fail}, job_id=job_id)
    assert first["status"] == "queued"
    # Backoff prevents burning attempt 2 immediately while next_run_at > now().
    assert delayed_queue.claim(job_id) is None
    with psycopg.connect(url) as conn:
        conn.execute(
            "UPDATE kb_job SET next_run_at=now() - interval '1 second' WHERE id=%s", (job_id,)
        )
    second = run_one(delayed_queue, {"sync": lambda _r: "ok"}, job_id=job_id)
    assert second["status"] == "succeeded"

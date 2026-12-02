import concurrent.futures
import threading

import pytest
import sqlalchemy

import emporia_api.database as database
import emporia_api.job_queue as job_queue
import emporia_api.models as models


pytestmark = pytest.mark.skipif(
    database.engine.dialect.name != "postgresql",
    reason="Concurrent row-lock verification requires PostgreSQL",
)


def test_two_postgres_workers_cannot_claim_the_same_queued_job(client, auth_headers):
    with database.SessionLocal() as session:
        membership = session.scalar(sqlalchemy.select(models.WorkspaceMembership))
        assert membership is not None
        job = models.BackgroundJob(
            workspace_id=membership.workspace_id,
            actor=membership.user_id,
            kind="agent",
            target_id="commerce-strategist",
            payload_json="{}",
            status="queued",
            attempts=0,
            max_attempts=3,
            available_at=models.utcnow(),
        )
        session.add(job)
        session.commit()
        job_id = job.id

    barrier = threading.Barrier(2)

    def claim(worker_id: str) -> str | None:
        with database.SessionLocal() as session:
            barrier.wait(timeout=10)
            return job_queue.claim_next_job(session, worker_id)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(claim, ("postgres-worker-a", "postgres-worker-b")))

    assert results.count(job_id) == 1
    assert results.count(None) == 1

    with database.SessionLocal() as session:
        claimed = session.get(models.BackgroundJob, job_id)
        assert claimed is not None
        assert claimed.status == "running"
        assert claimed.attempts == 1
        assert claimed.locked_by in {"postgres-worker-a", "postgres-worker-b"}
        assert claimed.locked_at is not None

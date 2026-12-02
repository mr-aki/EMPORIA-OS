from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import select

from emporia_api.database import SessionLocal, engine
from emporia_api.job_queue import claim_next_job
from emporia_api.models import BackgroundJob, WorkspaceMembership, utcnow


pytestmark = pytest.mark.skipif(
    engine.dialect.name != "postgresql",
    reason="Concurrent row-lock verification requires PostgreSQL",
)


def test_two_postgres_workers_cannot_claim_the_same_queued_job(client, auth_headers):
    with SessionLocal() as session:
        membership = session.scalar(select(WorkspaceMembership))
        assert membership is not None
        job = BackgroundJob(
            workspace_id=membership.workspace_id,
            actor=membership.user_id,
            kind="agent",
            target_id="commerce-strategist",
            payload_json="{}",
            status="queued",
            attempts=0,
            max_attempts=3,
            available_at=utcnow(),
        )
        session.add(job)
        session.commit()
        job_id = job.id

    barrier = Barrier(2)

    def claim(worker_id: str) -> str | None:
        with SessionLocal() as session:
            barrier.wait(timeout=10)
            return claim_next_job(session, worker_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(claim, ("postgres-worker-a", "postgres-worker-b")))

    assert results.count(job_id) == 1
    assert results.count(None) == 1

    with SessionLocal() as session:
        claimed = session.get(BackgroundJob, job_id)
        assert claimed is not None
        assert claimed.status == "running"
        assert claimed.attempts == 1
        assert claimed.locked_by in {"postgres-worker-a", "postgres-worker-b"}
        assert claimed.locked_at is not None

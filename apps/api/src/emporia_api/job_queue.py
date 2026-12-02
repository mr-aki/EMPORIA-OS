from datetime import timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from emporia_api.config import settings
from emporia_api.models import AuditEvent, BackgroundJob, WorkflowRun, utcnow


def claim_next_job(session: Session, worker_id: str) -> str | None:
    """Claim one job atomically; expired worker leases are eligible for recovery."""
    now = utcnow()
    expired_before = now - timedelta(seconds=settings.worker_lease_seconds)
    eligible = or_(
        and_(
            BackgroundJob.status.in_(("queued", "retry_wait")),
            BackgroundJob.available_at <= now,
        ),
        and_(
            BackgroundJob.status == "running",
            BackgroundJob.locked_at.is_not(None),
            BackgroundJob.locked_at <= expired_before,
        ),
    )

    # The conditional UPDATE is the arbitration point for lease exhaustion.
    # Only the worker that changes a still-running job can emit terminal audit events;
    # a concurrent cancellation or another recovery worker makes this UPDATE return no row.
    exhausted = session.execute(
        update(BackgroundJob)
        .where(
            BackgroundJob.status == "running",
            BackgroundJob.locked_at.is_not(None),
            BackgroundJob.locked_at <= expired_before,
            BackgroundJob.attempts >= BackgroundJob.max_attempts,
        )
        .values(
            status="failed",
            last_error="Worker lease expired after the maximum number of attempts",
            completed_at=now,
            locked_at=None,
            locked_by=None,
            updated_at=now,
        )
        .returning(
            BackgroundJob.id,
            BackgroundJob.workspace_id,
            BackgroundJob.actor,
            BackgroundJob.kind,
            BackgroundJob.result_id,
        )
        .execution_options(synchronize_session=False)
    ).mappings().all()
    for job in exhausted:
        if job["kind"] == "workflow":
            workflow = session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.id == job["result_id"],
                    WorkflowRun.workspace_id == job["workspace_id"],
                )
            )
            if workflow is not None and workflow.status not in {"completed", "failed", "cancelled"}:
                steps = workflow.steps
                for step in steps:
                    if step.get("status") in {"queued", "running"}:
                        step["status"] = "failed"
                        step["error_message"] = "Worker lease expired after the maximum number of attempts"
                        step["completed_at"] = now.isoformat()
                        workflow.failed_step = step.get("sequence")
                        break
                workflow.steps = steps
                workflow.status = "failed"
                workflow.error_message = "Worker lease expired after the maximum number of attempts"
                workflow.completed_at = now
                session.add(AuditEvent(
                    workspace_id=workflow.workspace_id,
                    actor=job["actor"],
                    action="workflow.failed",
                    resource_type="workflow_run",
                    resource_id=workflow.id,
                    detail="worker_lease_exhausted",
                ))
        session.add(AuditEvent(
            workspace_id=job["workspace_id"],
            actor=job["actor"],
            action="job.failed",
            resource_type="background_job",
            resource_id=job["id"],
            detail="worker_lease_expired",
        ))

    candidate = session.scalar(
        select(BackgroundJob)
        .where(eligible, BackgroundJob.attempts < BackgroundJob.max_attempts)
        .order_by(BackgroundJob.available_at.asc(), BackgroundJob.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if candidate is None:
        session.commit()
        return None

    claimed = session.execute(
        update(BackgroundJob)
        .where(
            BackgroundJob.id == candidate.id,
            eligible,
            BackgroundJob.attempts < BackgroundJob.max_attempts,
        )
        .values(
            status="running",
            locked_at=now,
            locked_by=worker_id,
            attempts=BackgroundJob.attempts + 1,
            updated_at=now,
            last_error="",
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        session.rollback()
        return None

    job_id = candidate.id
    session.commit()
    return job_id


def retry_delay_seconds(attempts: int) -> int:
    """Return bounded exponential retry delay for a one-based attempt counter."""
    exponent = max(0, attempts - 1)
    delay = settings.worker_backoff_base_seconds * (2**exponent)
    return min(delay, settings.worker_backoff_max_seconds)

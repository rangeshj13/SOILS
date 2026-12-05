"""A small job queue stored in Postgres.

Workers claim jobs with SELECT ... FOR UPDATE SKIP LOCKED, so several workers
can run at once without picking the same job. Failed jobs retry with a growing
delay until max_attempts.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job


def enqueue(db: Session, job_type: str, payload: dict, max_attempts: int = 3) -> Job:
    job = Job(type=job_type, payload=payload, max_attempts=max_attempts)
    db.add(job)
    db.flush()
    return job


def claim_next(db: Session) -> Job | None:
    """Claim one due job and mark it running. Caller must commit."""
    stmt = (
        select(Job)
        .where(Job.status == "queued", Job.run_after <= datetime.now(timezone.utc))
        .order_by(Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.execute(stmt).scalar_one_or_none()
    if job:
        job.status = "running"
        job.attempts += 1
    return job


def mark_done(job: Job) -> None:
    job.status = "done"
    job.last_error = None


def mark_failed(job: Job, error: str) -> None:
    job.last_error = error[:2000]
    if job.attempts >= job.max_attempts:
        job.status = "failed"
    else:
        job.status = "queued"
        job.run_after = datetime.now(timezone.utc) + timedelta(seconds=30 * 2 ** (job.attempts - 1))

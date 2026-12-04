"""PostgreSQL job queue: claim with SKIP LOCKED, retry with backoff, recover stale jobs."""
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from sqlalchemy import func, select, update

from app.audit import write_audit
from app.config import settings
from app.db.models import AgentRun, Job
from app.db.session import SessionLocal

log = logging.getLogger("nexus.jobs")

WORKER_ACTOR = "system:worker"
ACTIVE_STATUSES = ("queued", "running", "waiting_for_pm")


class JobTimeout(Exception):
    """The job ran past its deadline."""


class PermanentJobError(Exception):
    """Raise from a handler when retrying cannot help."""


class JobNotWaiting(Exception):
    """A resume was requested for a job without a pending PM wait."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class JobContext:
    job_id: int
    deadline: datetime
    lease_id: str | None = None
    resume_payload: dict | None = None
    current_stage: str | None = None
    stage_attempts: int = 0

    def heartbeat(self, progress: int | None = None) -> None:
        values: dict = {"heartbeat_at": utcnow()}
        if progress is not None:
            values["progress"] = max(0, min(100, int(progress)))
        with SessionLocal() as db:
            # The lease guard makes a stale worker's heartbeat a silent no-op once the
            # job has been recovered and claimed by someone else.
            db.execute(
                update(Job)
                .where(Job.id == self.job_id, Job.status == "running",
                       Job.lease_id == self.lease_id)
                .values(**values)
            )
            db.commit()

    def check_deadline(self) -> None:
        if utcnow() > self.deadline:
            stage = f" during stage '{self.current_stage}'" if self.current_stage else ""
            raise JobTimeout(f"job exceeded {settings.job_timeout_seconds}s{stage}")

    def begin_stage(self, stage: str) -> int:
        """Start or retry a stage, resetting its deadline and stage-local retry counter."""
        stage = (stage or "").strip()
        if not stage or len(stage) > 50:
            raise ValueError("stage must contain 1..50 non-whitespace characters")
        with SessionLocal() as db:
            job = db.scalar(select(Job).where(Job.id == self.job_id).with_for_update())
            if job is None or job.status != "running" or job.lease_id != self.lease_id:
                raise RuntimeError(
                    "cannot begin a stage: job is not running under this worker's lease"
                )
            if job.current_stage == stage:
                job.stage_attempts += 1
            else:
                job.current_stage = stage
                job.stage_attempts = 1
            job.heartbeat_at = utcnow()
            attempt = job.stage_attempts
            write_audit(
                db, WORKER_ACTOR, "job.stage_started", "job", job.id,
                after={"stage": stage, "stage_attempt": attempt},
            )
            db.commit()
        self.current_stage = stage
        self.stage_attempts = attempt
        self.deadline = utcnow() + timedelta(seconds=settings.job_timeout_seconds)
        return attempt


@dataclass(frozen=True)
class ParkedJob:
    """Explicit handler outcome for a durable job parked at a PM gate."""

    result_ref: str | None = None


Handler = Callable[[JobContext, dict], "str | None | ParkedJob"]
HANDLERS: dict[str, Handler] = {}


def register(job_type: str):
    def deco(fn: Handler) -> Handler:
        HANDLERS[job_type] = fn
        return fn

    return deco


def _msg(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


def claim_next_job(db) -> Job | None:
    """Atomically take the oldest runnable job. Rows locked by another worker are skipped."""
    job = db.scalar(
        select(Job)
        .where(Job.status == "queued", Job.available_at <= func.now())
        .order_by(Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    now = utcnow()
    job.status = "running"
    job.attempts += 1
    job.lease_id = str(uuid.uuid4())
    job.started_at = now
    job.heartbeat_at = now
    job.error = None
    write_audit(
        db, WORKER_ACTOR, "job.start", "job", job.id,
        after={"type": job.type, "attempt": job.attempts, "lease_id": job.lease_id},
    )
    db.commit()
    return job


def record_job_resume(db, job_id: int, payload: dict) -> bool:
    """Persist a resume decision while still waiting, before attempting to requeue.

    Call this in the same transaction as the business decision. If requeue is interrupted,
    recover_resumable_jobs() will find this durable payload and repair the job state.
    """
    job = db.get(Job, job_id, with_for_update=True)
    if job is None:
        raise JobNotWaiting(f"job {job_id} not found")
    if job.status != "waiting_for_pm":
        if job.status == "queued" and job.resume_payload == payload:
            return False
        raise JobNotWaiting(f"job {job_id} is not waiting for PM")
    if job.resume_payload is not None and job.resume_payload != payload:
        raise JobNotWaiting(f"job {job_id} already has a different resume decision")
    job.resume_payload = payload
    write_audit(
        db, WORKER_ACTOR, "job.resume_recorded", "job", job_id,
        after={"decision": payload.get("decision"), "stage": job.current_stage},
    )
    db.flush()
    return True


def requeue_waiting_job(db, job_id: int) -> bool:
    """Requeue a job with a previously persisted PM decision; caller owns the transaction."""
    job = db.get(Job, job_id, with_for_update=True)
    if job is None:
        raise JobNotWaiting(f"job {job_id} not found")
    if job.status == "queued" and job.resume_payload is not None:
        return False
    if job.status != "waiting_for_pm" or job.resume_payload is None:
        raise JobNotWaiting(f"job {job_id} has no persisted PM decision to resume")
    job.status = "queued"
    job.available_at = utcnow()
    job.heartbeat_at = None
    job.error = None
    write_audit(db, WORKER_ACTOR, "job.requeued", "job", job_id,
                after={"reason": "pm_decision", "stage": job.current_stage})
    db.flush()
    return True


def recover_resumable_jobs() -> int:
    """Repair the decision-committed / requeue-not-committed crash window."""
    count = 0
    with SessionLocal() as db:
        jobs = db.scalars(
            select(Job)
            .where(Job.status == "waiting_for_pm", Job.resume_payload.is_not(None))
            .with_for_update(skip_locked=True)
        ).all()
        for job in jobs:
            job.status = "queued"
            job.available_at = utcnow()
            job.heartbeat_at = None
            write_audit(db, WORKER_ACTOR, "job.resume_recovered", "job", job.id,
                        after={"stage": job.current_stage})
            count += 1
        db.commit()
    return count


def _settle_done(job_id: int, result_ref: str | None, lease_id: str | None) -> None:
    with SessionLocal() as db:
        job = db.get(Job, job_id, with_for_update=True)
        if job is None or job.status != "running" or job.lease_id != lease_id:
            return  # cancelled, recovered meanwhile, or claimed by another worker
        job.status = "done"
        job.progress = 100
        job.result_ref = result_ref
        job.finished_at = utcnow()
        job.resume_payload = None
        write_audit(db, WORKER_ACTOR, "job.done", "job", job_id, after={"result_ref": result_ref})
        db.commit()


def _settle_parked(job_id: int, parked: ParkedJob, lease_id: str | None) -> None:
    with SessionLocal() as db:
        job = db.get(Job, job_id, with_for_update=True)
        if job is None or job.status != "running" or job.lease_id != lease_id:
            return
        job.status = "waiting_for_pm"
        job.result_ref = parked.result_ref
        job.heartbeat_at = None
        job.resume_payload = None
        write_audit(db, WORKER_ACTOR, "job.waiting_for_pm", "job", job_id,
                    after={"stage": job.current_stage, "result_ref": parked.result_ref})
        db.commit()


def _settle_failure(job_id: int, exc: Exception, retryable: bool, lease_id: str | None) -> None:
    with SessionLocal() as db:
        job = db.get(Job, job_id, with_for_update=True)
        if job is None or job.status != "running" or job.lease_id != lease_id:
            return
        job.error = _msg(exc)
        retry_attempt = job.stage_attempts if job.current_stage else job.attempts
        if retryable and retry_attempt <= settings.job_max_retries:
            delay = settings.job_backoff_seconds * 2 ** (retry_attempt - 1)
            job.status = "queued"
            job.available_at = utcnow() + timedelta(seconds=delay)
            job.lease_id = None  # the next attempt gets a fresh lease
            action = "job.retry"
        else:
            job.status = "failed"
            job.finished_at = utcnow()
            action = "job.failed"
        write_audit(
            db, WORKER_ACTOR, action, "job", job_id,
            after={"error": job.error, "attempt": retry_attempt, "stage": job.current_stage},
        )
        db.commit()


def process_one() -> bool:
    """Claim and run one job. Returns False when nothing was runnable."""
    with SessionLocal() as db:
        job = claim_next_job(db)
        if job is None:
            return False
        job_id, job_type, params = job.id, job.type, dict(job.params or {})
        resume_payload = job.resume_payload
        current_stage, stage_attempts = job.current_stage, job.stage_attempts
        lease_id = job.lease_id
    ctx = JobContext(
        job_id=job_id,
        deadline=utcnow() + timedelta(seconds=settings.job_timeout_seconds),
        lease_id=lease_id,
        resume_payload=resume_payload,
        current_stage=current_stage,
        stage_attempts=stage_attempts,
    )
    try:
        handler = HANDLERS.get(job_type)
        if handler is None:
            raise PermanentJobError(f"no handler registered for '{job_type}'")
        result_ref = handler(ctx, params)
    except PermanentJobError as exc:
        log.warning("job %s failed permanently: %s", job_id, exc)
        _settle_failure(job_id, exc, retryable=False, lease_id=ctx.lease_id)
    except Exception as exc:  # noqa: BLE001  (any handler error is a job failure)
        log.exception("job %s raised", job_id)
        _settle_failure(job_id, exc, retryable=True, lease_id=ctx.lease_id)
    else:
        if isinstance(result_ref, ParkedJob):
            _settle_parked(job_id, result_ref, lease_id=ctx.lease_id)
        else:
            _settle_done(job_id, result_ref, lease_id=ctx.lease_id)
    return True


def recover_stale() -> int:
    """Running jobs whose worker stopped heart-beating go back to the queue (or fail)."""
    cutoff = utcnow() - timedelta(seconds=settings.job_stale_seconds)
    count = 0
    with SessionLocal() as db:
        stale = db.scalars(
            select(Job)
            .where(Job.status == "running", Job.heartbeat_at < cutoff)
            .with_for_update(skip_locked=True)
        ).all()
        for job in stale:
            old_lease = job.lease_id
            job.error = "worker stopped responding"
            # Invalidate the lease immediately: if the old worker wakes up, its
            # heartbeat/settle writes will no longer match and become no-ops.
            job.lease_id = None
            retry_attempt = job.stage_attempts if job.current_stage else job.attempts
            if retry_attempt <= settings.job_max_retries:
                job.status = "queued"
                job.available_at = utcnow()
            else:
                job.status = "failed"
                job.finished_at = utcnow()
            # A killed worker leaves its model calls "running" with a full token
            # reservation; without this the retry is refused by the per-job budget.
            for run in db.scalars(
                select(AgentRun).where(AgentRun.job_id == job.id, AgentRun.status == "running")
            ).all():
                run.status, run.error_code = "failed", "worker_lost"
                run.error, run.finished_at = "worker stopped responding", utcnow()
                run.reserved_tokens, run.reserved_cost_usd = 0, Decimal(0)
                write_audit(
                    db, WORKER_ACTOR, "agent.run.failed", "agent_run", run.id,
                    after={"job_id": job.id, "error_code": "worker_lost"},
                )
            write_audit(
                db, WORKER_ACTOR, "job.recovered", "job", job.id,
                after={"status": job.status, "attempt": retry_attempt, "stage": job.current_stage,
                       "invalidated_lease": old_lease},
            )
            count += 1
        db.commit()
    return count

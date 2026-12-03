"""Worker entry point and enqueue helper for unified project orchestration."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import write_audit
from app.db.models import Job, Project, Source
from app.orchestrator.checkpoints import postgres_checkpointer
from app.orchestrator.unified_graph import OrchestratorRunner
from app.services.jobs import JobContext, ParkedJob, PermanentJobError, register


def enqueue_initial_orchestration(db: Session, *, project_id: int, created_by: int) -> Job:
    project = db.get(Project, project_id)
    if project is None:
        raise ValueError("project not found")
    if project.status == "closed":
        raise ValueError("project_closed")
    if project.status != "setup":
        raise ValueError(f"use_rebuild: project is already '{project.status}'")
    has_sources = db.scalar(
        select(Source.id).where(
            Source.project_id == project_id,
            Source.phase == "initial",
            Source.content_text.is_not(None),
        ).limit(1)
    )
    if has_sources is None:
        raise ValueError("no_sources")
    active = db.scalar(
        select(Job.id).where(
            Job.project_id == project_id,
            Job.status.in_("queued", "running", "waiting_for_pm"),
        ).limit(1)
    )
    if active is not None:
        raise ValueError("agent_job_active")
    job = Job(
        project_id=project_id,
        type="orchestrator.run",
        params={"run_id": uuid.uuid4().hex, "mode": "initial", "start_stage": "extraction"},
        created_by=created_by,
    )
    db.add(job)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ValueError("orchestrator_active") from None
    write_audit(db, f"user:{created_by}", "orchestrator.started", "project", project_id,
                after={"job_id": job.id, "run_id": job.params["run_id"]})
    return job


@register("orchestrator.run")
def run_orchestrator(ctx: JobContext, params: dict) -> str | ParkedJob:
    project_id = params.get("project_id")
    if project_id is None:
        # The job row is the authoritative project link; this lookup avoids copying business data to state.
        from app.db.session import SessionLocal

        with SessionLocal() as db:
            job = db.get(Job, ctx.job_id)
            if job is None:
                raise PermanentJobError("job not found")
            project_id = job.project_id
    params = {**params, "project_id": int(project_id)}
    try:
        with postgres_checkpointer() as saver:
            return OrchestratorRunner(saver, ctx, params, thread_id=params.get("_thread_id")).run()
    except ValueError as exc:
        raise PermanentJobError(str(exc)) from exc

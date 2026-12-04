"""Worker entry point and enqueue helper for unified project orchestration."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import write_audit
from app.db.models import Job, PlanVersion, Project, Source, Task, UserStory
from app.orchestrator.checkpoints import postgres_checkpointer
from app.orchestrator.unified_graph import OrchestratorRunner
from app.services.jobs import (
    ACTIVE_STATUSES,
    JobContext,
    JobNotWaiting,
    ParkedJob,
    PermanentJobError,
    record_job_resume,
    register,
    requeue_waiting_job,
    utcnow,
)
from app.services.plan_versions import current_draft
from app.services.stale_markers import pending_stale_state


def enqueue_initial_orchestration(db: Session, *, project_id: int, created_by: int) -> Job:
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise ValueError("project not found")
    if project.status == "closed":
        raise ValueError("project_closed")
    if project.status != "setup":
        raise ValueError(f"use_rebuild: project is already '{project.status}'")
    from app.services.plan_versions import current_draft

    draft = current_draft(db, project_id)
    if draft is not None:
        raise ValueError(f"draft_pending: plan version {draft.version} is awaiting review")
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
        select(Job).where(
            Job.project_id == project_id,
            Job.status.in_(ACTIVE_STATUSES),
        ).limit(1)
    )
    if active is not None:
        raise ValueError("orchestrator_active" if active.type == "orchestrator.run" else "agent_job_active")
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


def enqueue_orchestrator_rebuild(db: Session, *, project_id: int, created_by: int) -> Job:
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise ValueError("project not found")
    if project.status == "closed":
        raise ValueError("project_closed")
    if project.status not in ("active", "planning"):
        raise ValueError(f"rebuild_not_allowed: project is '{project.status}'")
    if current_draft(db, project_id) is not None:
        raise ValueError("draft_pending: approve or reject the open plan draft before rebuilding")
    if db.scalar(select(PlanVersion.id).where(
        PlanVersion.project_id == project_id, PlanVersion.status == "approved"
    ).limit(1)) is None:
        raise ValueError("approved_plan_required")
    start_stage, marker_max_id = pending_stale_state(db, project_id)
    if start_stage is None:
        raise ValueError("nothing_stale")
    active = db.scalar(
        select(Job).where(Job.project_id == project_id, Job.status.in_(ACTIVE_STATUSES)).limit(1)
    )
    if active is not None:
        raise ValueError("orchestrator_active" if active.type == "orchestrator.run" else "agent_job_active")
    run_id = uuid.uuid4().hex
    job = Job(
        project_id=project_id,
        type="orchestrator.run",
        params={"run_id": run_id, "mode": "rebuild", "start_stage": start_stage,
                "stale_marker_max_id": marker_max_id},
        created_by=created_by,
    )
    db.add(job)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ValueError("orchestrator_active") from None
    write_audit(db, f"user:{created_by}", "orchestrator.rebuild_started", "project", project_id,
                after={"job_id": job.id, "run_id": run_id, "start_stage": start_stage,
                       "stale_marker_max_id": marker_max_id})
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


def waiting_orchestrator_job(db: Session, project_id: int, stage: str, *, lock: bool = False) -> Job | None:
    statement = select(Job).where(
        Job.project_id == project_id,
        Job.type == "orchestrator.run",
        Job.status == "waiting_for_pm",
        Job.current_stage == stage,
    )
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement.order_by(Job.id.desc()).limit(1))


def active_orchestrator_job(db: Session, project_id: int, stage: str | None = None) -> Job | None:
    statement = select(Job).where(
        Job.project_id == project_id,
        Job.type == "orchestrator.run",
        Job.status.in_(ACTIVE_STATUSES),
    )
    if stage is not None:
        statement = statement.where(Job.current_stage == stage)
    return db.scalar(statement.order_by(Job.id.desc()).limit(1))


def maybe_resume_planning_review(db: Session, project_id: int) -> bool:
    """Resume the parked Agent 2 review only after all story/task draft decisions are done."""
    job = waiting_orchestrator_job(db, project_id, "planning_review", lock=True)
    if job is None:
        return False
    draft_stories = db.scalar(
        select(func.count()).select_from(UserStory).where(
            UserStory.project_id == project_id, UserStory.review_status == "draft"
        )
    ) or 0
    draft_tasks = db.scalar(
        select(func.count()).select_from(Task).where(
            Task.project_id == project_id, Task.review_status == "draft"
        )
    ) or 0
    if draft_stories or draft_tasks:
        return False
    record_job_resume(db, job.id, {"decision": "review_complete"})
    return requeue_waiting_job(db, job.id)


def orchestrator_thread_status(db: Session, project_id: int, job: Job | None = None) -> dict:
    job = job or db.scalar(
        select(Job).where(Job.project_id == project_id, Job.type == "orchestrator.run")
        .order_by(Job.id.desc()).limit(1)
    )
    if job is None:
        return {"thread_id": f"project:{project_id}", "state": "not_started", "run_id": None,
                "interrupt": None, "values": {}}
    params = {**(job.params or {}), "project_id": project_id, "run_id": (job.params or {}).get("run_id", "")}
    context = JobContext(job_id=job.id, deadline=utcnow())
    with postgres_checkpointer() as saver:
        return OrchestratorRunner(
            saver, context, params, thread_id=(job.params or {}).get("_thread_id")
        ).status(project_id)


def persist_decision_and_requeue(db: Session, job: Job, payload: dict) -> bool:
    record_job_resume(db, job.id, payload)
    return requeue_waiting_job(db, job.id)

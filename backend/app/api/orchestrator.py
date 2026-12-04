from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.audit import write_audit
from app.auth.dependencies import require_role
from app.db.models import Job, User
from app.db.session import get_db
from app.schemas.job import JobOut
from app.services.jobs import ACTIVE_STATUSES
from app.services.orchestrator import (
    enqueue_initial_orchestration,
    enqueue_orchestrator_rebuild,
    orchestrator_thread_status,
)

router = APIRouter(prefix="/projects/{project_id}/orchestrator", tags=["orchestrator"])
PM = Depends(require_role("PM"))


@router.post("/start", response_model=JobOut, status_code=202)
def start(project_id: int, db: Session = Depends(get_db), user: User = PM):
    get_project_or_404(db, project_id)
    try:
        job = enqueue_initial_orchestration(db, project_id=project_id, created_by=user.id)
    except ValueError as exc:
        code = str(exc).split(":", 1)[0]
        status = 422 if code == "no_sources" else 409
        raise HTTPException(status, {"code": code, "message": str(exc)}) from exc
    db.commit()
    db.refresh(job)
    return job


@router.post("/rebuild", response_model=JobOut, status_code=202)
def rebuild(project_id: int, db: Session = Depends(get_db), user: User = PM):
    get_project_or_404(db, project_id)
    try:
        job = enqueue_orchestrator_rebuild(db, project_id=project_id, created_by=user.id)
    except ValueError as exc:
        code = str(exc).split(":", 1)[0]
        status = 404 if code == "project not found" else 409
        raise HTTPException(status, {"code": code, "message": str(exc)}) from exc
    db.commit()
    db.refresh(job)
    return job


@router.get("")
def status(project_id: int, db: Session = Depends(get_db), user: User = PM):
    get_project_or_404(db, project_id)
    job = db.scalar(
        select(Job).where(Job.project_id == project_id, Job.type == "orchestrator.run")
        .order_by(Job.id.desc()).limit(1)
    )
    thread = orchestrator_thread_status(db, project_id, job)
    values = thread.get("values") or {}
    return {
        "project_id": project_id,
        "job": JobOut.model_validate(job) if job else None,
        "stage": values.get("stage") or (job.current_stage if job else None),
        "gate": thread.get("interrupt"),
        "outcome": values.get("outcome"),
        "run_id": thread.get("run_id"),
    }


@router.post("/retry", response_model=JobOut, status_code=202)
def retry(project_id: int, db: Session = Depends(get_db), user: User = PM):
    get_project_or_404(db, project_id)
    job = db.scalar(
        select(Job).where(Job.project_id == project_id, Job.type == "orchestrator.run")
        .order_by(Job.id.desc()).limit(1).with_for_update()
    )
    if job is None or job.status != "failed":
        raise HTTPException(409, {"code": "not_retryable", "message": "There is no failed orchestration run to retry."})
    job.status = "queued"
    job.stage_attempts = 0
    job.available_at = datetime.now(timezone.utc)
    job.error = None
    job.finished_at = None
    write_audit(db, f"user:{user.id}", "orchestrator.retry_requested", "job", job.id,
                after={"stage": job.current_stage, "run_id": (job.params or {}).get("run_id")})
    db.commit()
    db.refresh(job)
    return job


@router.post("/cancel")
def cancel(project_id: int, db: Session = Depends(get_db), user: User = PM):
    get_project_or_404(db, project_id)
    job = db.scalar(
        select(Job).where(Job.project_id == project_id, Job.type == "orchestrator.run")
        .order_by(Job.id.desc()).limit(1).with_for_update()
    )
    if job is None or job.status not in ("queued", "waiting_for_pm"):
        raise HTTPException(409, {"code": "not_cancellable", "message": "Only queued or PM-waiting runs can be cancelled."})
    before = job.status
    job.status = "cancelled"
    job.finished_at = datetime.now(timezone.utc)
    write_audit(db, f"user:{user.id}", "orchestrator.cancelled", "job", job.id,
                before={"status": before}, after={"status": "cancelled", "stage": job.current_stage})
    db.commit()
    return {"project_id": project_id, "job_id": job.id, "status": "cancelled"}

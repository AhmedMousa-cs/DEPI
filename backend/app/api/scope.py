from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.auth.dependencies import require_role
from app.audit import write_audit
from app.db.models import Job, Project, User
from app.db.session import get_db
from app.orchestrator.checkpoints import postgres_checkpointer
from app.orchestrator.scope_gate import GateNotAllowed, GateNotWaiting, ScopeGate
from app.services.jobs import JobNotWaiting
from app.services.orchestrator import (
    active_orchestrator_job,
    orchestrator_thread_status,
    persist_decision_and_requeue,
    waiting_orchestrator_job,
)
from app.services.scope import requirement_counts

# Everything about scope approval is PM-only (Blueprint section 3).
router = APIRouter(prefix="/projects/{project_id}/scope", tags=["scope"])


class ApproveBody(BaseModel):
    """decided_by is NOT accepted: it always comes from the authenticated PM."""
    model_config = ConfigDict(extra="forbid")
    comment: str = Field(default="", max_length=2000)


def _orchestrator_owns_project(db: Session, project_id: int) -> bool:
    """True when this project was started by the unified orchestrator at least once.

    Such a project stores its scope gate in the orchestrator graph thread, so the legacy
    ScopeGate must never be touched for it (the legacy thread was never opened).
    """
    return db.scalar(
        select(Job.id).where(
            Job.project_id == project_id,
            Job.type == "orchestrator.run",
        ).limit(1)
    ) is not None


def _orchestrator_not_at_gate() -> HTTPException:
    return HTTPException(409, {
        "code": "orchestrator_not_at_scope_gate",
        "message": "This project runs through the unified orchestrator. Its extraction stage "
                   "has not reached the scope gate yet (or already passed it). "
                   "Refresh and try again shortly.",
    })


def _payload(db: Session, project: Project, gate: dict) -> dict:
    db.refresh(project)
    return {
        "project_status": project.status,
        "gate": gate["state"],
        "run_id": gate["run_id"],
        "result": gate["result"],
        "counts": requirement_counts(db, project.id),
    }


@router.get("/status")
def scope_status(project_id: int, db: Session = Depends(get_db), user: User = Depends(require_role("PM"))):
    project = get_project_or_404(db, project_id)
    job = active_orchestrator_job(db, project_id, "scope_gate")
    if job is not None:
        thread = orchestrator_thread_status(db, project_id, job)
        return _payload(db, project, {
            "state": thread["state"], "run_id": thread.get("run_id"), "result": None,
        })
    if _orchestrator_owns_project(db, project_id):
        # Orchestrator-owned: no scope gate parked right now means extraction has not
        # reached it yet (or it already passed). Never read the legacy gate thread.
        return _payload(db, project, {"state": "not_started", "run_id": None, "result": None})
    with postgres_checkpointer() as saver:
        gate = ScopeGate(saver).status(project_id)
    return _payload(db, project, gate)


@router.post("/open")
def open_scope_gate(project_id: int, db: Session = Depends(get_db), user: User = Depends(require_role("PM"))):
    """Normally opened by the extraction job; use this to retry if that step failed or to re-review."""
    project = get_project_or_404(db, project_id)
    counts = requirement_counts(db, project_id)
    if sum(counts.values()) - counts["unverified_drafts"] == 0:
        raise HTTPException(409, "No requirements yet: run the extraction first.")
    job = waiting_orchestrator_job(db, project_id, "scope_gate")
    if job is not None:
        thread = orchestrator_thread_status(db, project_id, job)
        return _payload(db, project, {
            "state": thread["state"], "run_id": thread.get("run_id"), "result": None,
        })
    if _orchestrator_owns_project(db, project_id):
        raise _orchestrator_not_at_gate()
    with postgres_checkpointer() as saver:
        try:
            gate = ScopeGate(saver).open(project_id)
        except GateNotAllowed as exc:
            raise HTTPException(409, str(exc))
    return _payload(db, project, gate)


@router.post("/approve")
def approve_scope(project_id: int, body: ApproveBody, db: Session = Depends(get_db),
                  user: User = Depends(require_role("PM"))):
    project = get_project_or_404(db, project_id)
    counts = requirement_counts(db, project_id)
    if counts["draft"] > 0:
        raise HTTPException(409, {"message": "Decide on every requirement before approving the scope.",
                                  "drafts": counts["draft"]})
    if counts["approved"] == 0:
        raise HTTPException(409, {"message": "The scope needs at least one approved requirement."})
    job = waiting_orchestrator_job(db, project_id, "scope_gate", lock=True)
    if job is not None:
        project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
        counts = requirement_counts(db, project_id)
        if counts["draft"] > 0 or counts["approved"] == 0:
            db.rollback()
            raise HTTPException(409, {"message": "The scope changed while it was being approved.", **counts})
        before_status = project.status
        if project.status == "scope_review":
            project.status = "planning"
        elif project.status != "active":
            db.rollback()
            raise HTTPException(409, f"Scope approval is not allowed while project is '{project.status}'.")
        run_id = (job.params or {}).get("run_id")
        write_audit(db, f"user:{user.id}", "orchestrator.scope_approved", "project", project_id,
                    before={"status": before_status},
                    after={"status": project.status, "run_id": run_id, "comment": body.comment or None,
                           **counts})
        try:
            persist_decision_and_requeue(db, job, {"decision": "approved"})
        except JobNotWaiting as exc:
            db.rollback()
            raise HTTPException(409, str(exc)) from exc
        db.commit()
        return _payload(db, project, {
            "state": "completed", "run_id": run_id,
            "result": {"outcome": "approved", "written": True},
        })

    active = active_orchestrator_job(db, project_id, "scope_gate")
    if active is not None and active.resume_payload is not None:
        raise HTTPException(409, {"code": "scope_already_approved", "message": "The scope is already approved."})
    if _orchestrator_owns_project(db, project_id):
        raise _orchestrator_not_at_gate()
    with postgres_checkpointer() as saver:
        try:
            gate = ScopeGate(saver).approve(project_id, user.id, body.comment)
        except GateNotWaiting as exc:
            gate = ScopeGate(saver).status(project_id)
            result = gate.get("result") or {}
            if gate["state"] == "completed" and result.get("outcome") == "approved" and result.get("written"):
                raise HTTPException(409, {"code": "scope_already_approved",
                                          "message": "The scope is already approved."})
            raise HTTPException(409, str(exc))
    if not (gate.get("result") or {}).get("written"):
        raise HTTPException(409, "The scope was not approved (requirements changed meanwhile). "
                                 "Re-open the gate and try again.")
    return _payload(db, project, gate)

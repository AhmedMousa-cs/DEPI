"""API endpoints for rebuild runs, milestones, and task locking."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.auth.dependencies import require_project_access, require_role
from app.db.models import ProjectMilestone, RebuildRun, Task, User
from app.db.session import get_db
from app.schemas.rebuild import (
    MilestoneCreate,
    MilestoneOut,
    RebuildCreate,
    RebuildRunOut,
    TaskLockUpdate,
)
from app.services.rebuild import RebuildError, execute_selective_rebuild, get_rebuild_diff_summary

router = APIRouter(prefix="/projects/{project_id}", tags=["rebuild"])


@router.post("/rebuild", response_model=RebuildRunOut, status_code=201)
def trigger_rebuild(
    project_id: int,
    body: RebuildCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    try:
        run = execute_selective_rebuild(
            db,
            project_id=project_id,
            trigger_type=body.trigger_type,
            input_revision=body.input_revision,
            decision_id=body.decision_id,
            risk_only=body.risk_only,
            created_by=user.email if hasattr(user, "email") else "pm",
        )
        return run
    except RebuildError as e:
        raise HTTPException(409, str(e)) from e
    except Exception as e:
        raise HTTPException(400, str(e)) from e


@router.get("/rebuild-runs", response_model=list[RebuildRunOut])
def list_rebuild_runs(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_project_access),
):
    get_project_or_404(db, project_id)
    runs = db.scalars(
        select(RebuildRun)
        .where(RebuildRun.project_id == project_id)
        .order_by(RebuildRun.created_at.desc())
    ).all()
    return list(runs)


@router.get("/rebuild/latest-diff", response_model=dict)
def get_latest_rebuild_diff(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    summary = get_rebuild_diff_summary(db, project_id, rebuild_run_id=None)
    if not summary:
        raise HTTPException(404, "No rebuild run found")
    return summary


@router.get("/rebuild/runs/{run_id}/diff", response_model=dict)
def get_rebuild_run_diff(
    project_id: int,
    run_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    summary = get_rebuild_diff_summary(db, project_id, rebuild_run_id=run_id)
    if not summary:
        raise HTTPException(404, "Rebuild run not found")
    return summary



@router.post("/milestones", response_model=MilestoneOut, status_code=201)
def create_milestone(
    project_id: int,
    body: MilestoneCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    milestone = ProjectMilestone(
        project_id=project_id,
        title=body.title,
        due_date=body.due_date,
    )
    db.add(milestone)
    db.commit()
    db.refresh(milestone)
    return milestone


@router.get("/milestones", response_model=list[MilestoneOut])
def list_milestones(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_project_access),
):
    get_project_or_404(db, project_id)
    milestones = db.scalars(
        select(ProjectMilestone)
        .where(ProjectMilestone.project_id == project_id)
        .order_by(ProjectMilestone.due_date.asc(), ProjectMilestone.id.desc())
    ).all()
    return list(milestones)


@router.patch("/tasks/{task_id}/lock", response_model=dict)
def toggle_task_lock(
    project_id: int,
    task_id: int,
    body: TaskLockUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    task = db.get(Task, task_id)
    if not task or task.project_id != project_id:
        raise HTTPException(404, "Task not found")

    if body.milestone_id is not None:
        ms = db.get(ProjectMilestone, body.milestone_id)
        if not ms or ms.project_id != project_id:
            raise HTTPException(404, "Milestone not found")
        task.milestone_id = body.milestone_id

    task.is_locked = body.is_locked
    task.locked_by_pm = body.is_locked

    db.commit()
    db.refresh(task)
    return {
        "status": "success",
        "task_id": task.id,
        "is_locked": task.is_locked,
        "milestone_id": task.milestone_id,
    }

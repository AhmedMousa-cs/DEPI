"""PM-only change proposals and the publication status of their staged plans."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.auth.dependencies import require_role
from app.db.models import ChangeRequest, Notification, PlanVersion
from app.db.session import get_db
from app.schemas.changes import ChangeDecision, ChangeRequestOut, TaskChangeProposal
from app.services.changes import ChangeError, decide_change, propose_task_change
from app.services.rebuild import execute_selective_rebuild

router = APIRouter(prefix="/projects/{project_id}", tags=["changes"])


def _change_query(project_id: int):
    return (
        select(ChangeRequest, PlanVersion.version, PlanVersion.status, PlanVersion.approved_at)
        .outerjoin(PlanVersion, and_(PlanVersion.id == ChangeRequest.plan_version_id,
                                     PlanVersion.project_id == ChangeRequest.project_id))
        .where(ChangeRequest.project_id == project_id)
    )


def _change_response(change: ChangeRequest, version: int | None, status: str | None,
                     approved_at: datetime | None) -> ChangeRequestOut:
    result = ChangeRequestOut.model_validate(change)
    result.plan_version = version
    if approved_at is not None or status == "approved":
        result.publication_status = "published"
    elif status == "draft":
        result.publication_status = "pending"
    elif status in ("rejected", "superseded"):
        result.publication_status = status
    return result


@router.get("/changes", response_model=list[ChangeRequestOut])
def list_changes(
    project_id: int,
    status: str | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    stmt = _change_query(project_id)
    if status:
        stmt = stmt.where(ChangeRequest.status == status)
    return [_change_response(*row) for row in db.execute(stmt.order_by(ChangeRequest.id.desc()))]


@router.post("/changes", response_model=ChangeRequestOut, status_code=201)
def propose_change(
    project_id: int,
    body: TaskChangeProposal,
    db: Session = Depends(get_db),
    user=Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    try:
        cr = propose_task_change(
            db, project_id=project_id, task_id=body.task_id,
            after=body.model_dump(mode="json", exclude={"task_id", "reason"}, exclude_none=True),
            reason=body.reason, pm=user,
        )
    except ChangeError as e:
        raise HTTPException(e.status_code, e.detail) from e
    db.commit()
    db.refresh(cr)
    return cr


@router.post("/changes/{change_id}/decision", response_model=ChangeRequestOut)
def decide_change_request(
    project_id: int,
    change_id: int,
    body: ChangeDecision,
    db: Session = Depends(get_db),
    user=Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    pm_comment = body.pm_comment or body.comment or None
    try:
        cr = decide_change(
            db, project_id=project_id, change_id=change_id,
            decision=body.decision, comment=pm_comment, pm=user,
        )
    except ChangeError as e:
        raise HTTPException(e.status_code, e.detail) from e
    if body.decision in ("approved", "approve", "edit_accept"):
        try:
            with db.begin_nested():
                execute_selective_rebuild(
                    db,
                    project_id=project_id,
                    trigger_type="requirement_change",
                    input_revision=f"change-accepted-{change_id}",
                    decision_id=change_id,
                    risk_only=False,
                    created_by=user.email if hasattr(user, "email") else "pm",
                )
        except Exception:
            pass
    db.add(Notification(
        role_target="TL",
        project_id=project_id,
        kind=f"change_{body.decision}",
        title=f"Change Request: {body.decision}",
        body=pm_comment or "PM updated your request",
        link_tab="updates",
    ))
    row = db.execute(_change_query(project_id).where(ChangeRequest.id == cr.id)).one()
    result = _change_response(*row)
    db.commit()
    return result

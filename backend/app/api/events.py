"""API endpoints for execution events and event conversion to change requests."""
from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.auth.dependencies import require_project_access, require_role
from app.db.models import ExecutionEvent, Notification, Task, User
from app.db.session import get_db
from app.schemas.changes import ChangeRequestOut
from app.schemas.events import ExecutionEventCreate, ExecutionEventOut
from app.services.changes import ChangeError, propose_task_change
from app.services.event_interpreter import interpret_execution_event
from app.services.rebuild import execute_selective_rebuild
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/projects/{project_id}", tags=["events"])


class EventChangeProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task_id: int | None = Field(default=None, gt=0)
    title: str | None = Field(default=None, min_length=5, max_length=200)
    estimate_hours: float | None = Field(default=None, ge=0.5, le=500)
    start: date | None = None
    end: date | None = None
    assignee_member_id: int | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, max_length=2000)


@router.post("/events", response_model=ExecutionEventOut, status_code=201)
def create_event(
    project_id: int,
    body: ExecutionEventCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_project_access),
):
    get_project_or_404(db, project_id)
    event = interpret_execution_event(db, project_id=project_id, raw_text=body.raw_text, user=user)

    if body.target_task_id is not None:
        t = db.get(Task, body.target_task_id)
        if not t or t.project_id != project_id:
            raise HTTPException(404, "Task not found")
        event.target_task_id = body.target_task_id

    if body.event_type is not None:
        event.event_type = body.event_type
    if body.milestone_id is not None:
        event.milestone_id = body.milestone_id
    if body.confidence is not None:
        event.confidence = body.confidence
    if body.evidence is not None:
        event.evidence = body.evidence

    db.flush()

    if event.event_type == "blocker_note" or event.category == "blocker" or event.event_type == "progress":
        if event.target_task_id:
            t = db.get(Task, event.target_task_id)
            if t and t.project_id == project_id:
                if event.event_type == "blocker_note" or event.category == "blocker":
                    t.status = "blocked"
                db.flush()
        try:
            with db.begin_nested():
                trigger_type = "blocker" if (event.event_type == "blocker_note" or event.category == "blocker") else "progress"
                execute_selective_rebuild(
                    db,
                    project_id=project_id,
                    trigger_type=trigger_type,
                    input_revision=f"event-{event.id}",
                    decision_id=None,
                    risk_only=False,
                    created_by=user.email if hasattr(user, "email") else "agent_event",
                )
        except Exception:
            pass

    if event.event_type in ("blocker", "blocker_note") or "blocker" in event.raw_text.lower() or "critical" in event.raw_text.lower():
        db.add(Notification(
            role_target="PM",
            project_id=project_id,
            kind="critical_blocker",
            title="Critical Blocker Reported",
            body=event.raw_text[:200],
            link_tab="decisions",
        ))

    db.commit()
    db.refresh(event)
    return event


@router.get("/events", response_model=list[ExecutionEventOut])
def list_events(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_project_access),
):
    get_project_or_404(db, project_id)
    return list(
        db.scalars(
            select(ExecutionEvent)
            .where(ExecutionEvent.project_id == project_id)
            .order_by(ExecutionEvent.id.desc())
        )
    )


@router.post("/events/{event_id}/convert-to-change", response_model=ChangeRequestOut, status_code=201)
def convert_event_to_change(
    project_id: int,
    event_id: int,
    body: EventChangeProposal | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    event = db.get(ExecutionEvent, event_id)
    if event is None or event.project_id != project_id:
        raise HTTPException(404, "Execution event not found")

    task_id = body.task_id if body and body.task_id else event.target_task_id
    if not task_id:
        raise HTTPException(422, "Execution event has no target task ID to convert into a change request")

    reason = body.reason if body and body.reason else (event.summary or event.raw_text)

    # When a blocker_note is converted, ensure the target task's status supports "blocked" without resetting its existing progress value.
    if event.event_type == "blocker_note" or event.category == "blocker":
        t = db.get(Task, task_id)
        if t and t.project_id == project_id:
            t.status = "blocked"
            db.flush()

    after = body.model_dump(mode="json", exclude={"task_id", "reason"}, exclude_none=True) if body else {}
    if not after:
        raise HTTPException(422, "Provide task changes (e.g. end date, estimate, title) to propose a change")

    try:
        cr = propose_task_change(
            db,
            project_id=project_id,
            task_id=task_id,
            after=after,
            reason=reason,
            pm=user,
        )
    except ChangeError as e:
        raise HTTPException(e.status_code, e.detail) from e

    db.commit()
    db.refresh(cr)
    return cr

"""API endpoints for project decision memory, structured options, and decision application."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.auth.dependencies import require_role
from app.db.models import Decision, User
from app.db.session import get_db
from app.schemas.decisions import (
    DecisionApplyRequest,
    DecisionCreateRequest,
    DecisionOptionsRequest,
    DecisionOptionsResponse,
    DecisionResponse,
)
from app.schemas.rebuild import RebuildRunOut
from app.services.decisions import (
    apply_decision_and_rebuild,
    generate_decision_options,
    get_project_decision_memory,
    record_pm_decision,
)

router = APIRouter(prefix="/projects/{project_id}/decisions", tags=["decisions"])


@router.post("/options", response_model=DecisionOptionsResponse)
def post_decision_options(
    project_id: int,
    body: DecisionOptionsRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    context_type = body.context_type if body else "schedule_variance"
    context_id = body.context_id if body else None
    summary = body.summary if body else ""
    options = generate_decision_options(
        db=db,
        project_id=project_id,
        context_type=context_type,
        context_id=context_id,
        summary=summary,
    )
    return {"options": options, "past_memory": get_project_decision_memory(db, project_id)}


@router.post("", response_model=DecisionResponse, status_code=201)
def create_decision(
    project_id: int,
    body: DecisionCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    return record_pm_decision(
        db=db,
        project_id=project_id,
        title=body.title,
        rationale=body.rationale,
        chosen_option_key=body.chosen_option_key,
        options=body.options,
        constraints=body.constraints,
        source_event_id=body.source_event_id,
        source_change_id=body.source_change_id,
        created_by=user.id,
    )


@router.get("", response_model=list[DecisionResponse])
def list_decisions(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    return list(
        db.scalars(
            select(Decision)
            .where(Decision.project_id == project_id)
            .order_by(Decision.decided_at.desc())
        )
    )


@router.post("/{decision_id}/apply", response_model=RebuildRunOut, status_code=201)
def apply_decision(
    project_id: int,
    decision_id: int,
    body: DecisionApplyRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    decision = db.get(Decision, decision_id)
    if not decision or decision.project_id != project_id:
        raise HTTPException(404, "Decision not found")
    try:
        return apply_decision_and_rebuild(
            db=db,
            project_id=project_id,
            decision_id=decision_id,
            input_revision=body.input_revision if body else None,
        )
    except ValueError as e:
        raise HTTPException(409, str(e)) from e

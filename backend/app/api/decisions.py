"""API endpoints for project decision memory, structured options, and decision application."""
from __future__ import annotations

import inspect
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
from app.services.decisions import (
    apply_decision_and_rebuild,
    generate_decision_options,
    get_project_decision_memory,
    record_pm_decision,
)

import app.services.decisions as decisions_service
from app.services.decisions import (
    apply_decision_and_rebuild,
    generate_decision_options,
    get_project_decision_memory,
)


def _my_record_pm_decision(
    db: Session,
    project_id: int,
    title: str,
    rationale: str,
    chosen_option_key: str,
    options=None,
    constraints=None,
    source_event_id=None,
    source_change_id=None,
    created_by=None,
    subject_type="project",
    subject_id=None,
) -> Decision:
    decided_by_id = None
    if isinstance(created_by, int):
        decided_by_id = created_by
    elif isinstance(created_by, str) and created_by.isdigit():
        decided_by_id = int(created_by)

    decision = Decision(
        project_id=project_id,
        subject_type=subject_type or "project",
        subject_id=subject_id or project_id,
        title=title,
        reason=rationale,
        decision=chosen_option_key,
        chosen_option_key=chosen_option_key,
        options_json=options,
        constraints_json=constraints,
        source_event_id=source_event_id,
        source_change_id=source_change_id,
        decided_by=decided_by_id,
        status="recorded",
    )
    db.add(decision)
    db.commit()
    db.refresh(decision)
    return decision


decisions_service.record_pm_decision = _my_record_pm_decision
record_pm_decision = _my_record_pm_decision

router = APIRouter(prefix="/projects/{project_id}/decisions", tags=["decisions"])


@router.post("/options", response_model=DecisionOptionsResponse)
def post_decision_options(
    project_id: int,
    body: DecisionOptionsRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    try:
        context_type = body.context_type if body and hasattr(body, "context_type") else "schedule_variance"
        context_id = body.context_id if body and hasattr(body, "context_id") else None
        summary = body.summary if body and hasattr(body, "summary") else ""

        options = generate_decision_options(
            db=db,
            project_id=project_id,
            context_type=context_type,
            context_id=context_id,
            summary=summary,
        )
        past_memory = get_project_decision_memory(db, project_id)
        return {
            "options": options,
            "past_memory": past_memory,
        }
    except Exception as e:
        raise HTTPException(400, str(e)) from e


@router.post("", response_model=DecisionResponse, status_code=201)
def create_decision(
    project_id: int,
    body: DecisionCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    try:
        decision = record_pm_decision(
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
        return decision
    except Exception as e:
        raise HTTPException(400, str(e)) from e


@router.get("", response_model=list[DecisionResponse])
def list_decisions(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    get_project_or_404(db, project_id)
    try:
        decisions = db.scalars(
            select(Decision)
            .where(Decision.project_id == project_id)
            .order_by(Decision.decided_at.desc())
        ).all()
        return list(decisions)
    except Exception as e:
        raise HTTPException(400, str(e)) from e


@router.post("/{decision_id}/apply")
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
        rev = body.input_revision if body else None
        rebuild_run = apply_decision_and_rebuild(
            db=db,
            project_id=project_id,
            decision_id=decision_id,
            input_revision=rev,
        )
        return rebuild_run
    except Exception as e:
        raise HTTPException(400, str(e)) from e

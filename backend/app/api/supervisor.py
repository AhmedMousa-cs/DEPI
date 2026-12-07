"""PM-only supervisor recommendation and disposition endpoints."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.auth.dependencies import require_role
from app.db.models import User
from app.db.session import get_db
from app.schemas.changes import TaskChangeProposal
from app.services.changes import ChangeError
from app.services.decision_history import decision_outcome, supervisor_decision_rows
from app.supervisor.recommend import (
    propose_approved_decision_change,
    record_recommendation_decision,
    recommendations,
)

router = APIRouter(prefix="/supervisor", tags=["supervisor"])


class RecommendationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    recommendation: dict
    decision: Literal["approve", "reject", "modify", "request_info", "defer"]
    note: str = Field(default="", max_length=2000)


@router.get("/recommendations")
def get_recommendations(db: Session = Depends(get_db), user: User = Depends(require_role("PM"))):
    return {"recommendations": recommendations(db, user),
            "generated_at": datetime.now(timezone.utc).isoformat()}


@router.get("/decisions")
def get_decision_history(
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_role("PM")),
):
    """Return recent supervisor dispositions with their linked change/plan outcome."""
    return {"decisions": supervisor_decision_rows(db, limit),
            "generated_at": datetime.now(timezone.utc).isoformat()}


@router.post("/projects/{project_id}/recommendations/decision", status_code=201)
def decide_recommendation(project_id: int, body: RecommendationDecision,
                          db: Session = Depends(get_db), user: User = Depends(require_role("PM"))):
    get_project_or_404(db, project_id)
    try:
        row = record_recommendation_decision(db, project_id=project_id,
                    recommendation=body.recommendation, decision=body.decision,
                    note=body.note, created_by=user.id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": row.id, "project_id": row.project_id, "decision": row.decision,
            "status": row.status, "evidence": body.recommendation["evidence"]}


@router.post("/projects/{project_id}/decisions/{decision_id}/proposed_changes", status_code=201)
def propose_decision_change(project_id: int, decision_id: int, body: TaskChangeProposal,
                           db: Session = Depends(get_db), user: User = Depends(require_role("PM"))):
    get_project_or_404(db, project_id)
    try:
        row = propose_approved_decision_change(
            db, decision_id=decision_id, project_id=project_id, task_id=body.task_id,
            after=body.model_dump(mode="json", exclude={"task_id", "reason"}, exclude_none=True),
            reason=body.reason, pm=user,
        )
    except (ValueError, ChangeError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": row.id, "project_id": row.project_id, "status": row.status,
            "plan_version_id": row.plan_version_id, "payload": row.payload}

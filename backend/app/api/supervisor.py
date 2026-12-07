"""PM-only supervisor recommendation and disposition endpoints."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.auth.dependencies import require_role
from app.db.models import ChangeRequest, Decision, PlanVersion, Project, User
from app.db.session import get_db
from app.schemas.changes import TaskChangeProposal
from app.services.changes import ChangeError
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


DISPOSITION_LABELS = {
    "approve": "Approved",
    "reject": "Rejected",
    "modify": "Modified",
    "request_info": "Info requested",
    "defer": "Deferred",
}


def decision_outcome(disposition: str, change_status: str | None,
                     plan_status: str | None) -> tuple[str, str]:
    """Map a recorded disposition and its linked records to a readable outcome."""
    if disposition == "reject":
        return "rejected", "Rejected - no plan change"
    if disposition == "defer":
        return "deferred", "Deferred for later review"
    if disposition == "request_info":
        return "info_requested", "Waiting for more information"
    if disposition == "modify":
        return "modify_noted", "Modification noted for the team"
    if change_status is None:
        return "recorded", "Recorded - no plan change"
    if change_status == "rejected":
        return "change_rejected", "Change rejected"
    if change_status == "draft":
        return "change_in_review", "Change draft awaiting review"
    if change_status == "approved":
        if plan_status == "approved":
            return "published", "Change published to the plan"
        if plan_status == "draft":
            return "plan_review_pending", "Change accepted - plan review pending"
        if plan_status in ("rejected", "superseded"):
            return "plan_archived", f"Staged plan {plan_status}"
        return "change_accepted", "Change accepted"
    return "recorded", "Recorded"


def _is_supervisor_decision(decision: Decision) -> bool:
    if decision.subject_type == "supervisor_recommendation":
        return True
    constraints = decision.constraints_json if isinstance(decision.constraints_json, dict) else {}
    return "disposition" in constraints and isinstance(constraints.get("evidence"), dict)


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
    rows = db.execute(
        select(Decision, Project.name, ChangeRequest.status,
               PlanVersion.id, PlanVersion.status, User.name)
        .join(Project, Project.id == Decision.project_id)
        .outerjoin(ChangeRequest, ChangeRequest.id == Decision.source_change_id)
        .outerjoin(PlanVersion, PlanVersion.id == ChangeRequest.plan_version_id)
        .outerjoin(User, User.id == Decision.decided_by)
        .order_by(Decision.decided_at.desc(), Decision.id.desc())
        .limit(300)
    ).all()
    items = []
    for decision, project_name, change_status, plan_id, plan_status, decided_by_name in rows:
        if not _is_supervisor_decision(decision):
            continue
        constraints = decision.constraints_json if isinstance(decision.constraints_json, dict) else {}
        evidence = constraints.get("evidence") if isinstance(constraints.get("evidence"), dict) else {}
        disposition = decision.decision or constraints.get("disposition") or "recorded"
        outcome_key, outcome_label = decision_outcome(disposition, change_status, plan_status)
        items.append({
            "id": decision.id,
            "project_id": decision.project_id,
            "project_name": project_name,
            "rule": decision.title,
            "subject": evidence.get("subject") or decision.title,
            "severity": evidence.get("severity") or "medium",
            "disposition": disposition,
            "disposition_label": DISPOSITION_LABELS.get(disposition, disposition.title()),
            "note": decision.reason or "",
            "decided_at": decision.decided_at.isoformat() if decision.decided_at else None,
            "decided_by_name": decided_by_name,
            "source_change_id": decision.source_change_id,
            "change_status": change_status,
            "plan_version_id": plan_id,
            "plan_version_status": plan_status,
            "outcome_key": outcome_key,
            "outcome_label": outcome_label,
        })
        if len(items) >= limit:
            break
    return {"decisions": items,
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

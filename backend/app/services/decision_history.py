"""Supervisor decision history: PM dispositions and the outcome each one links to.

Shared by the Decision center API and the PM assistant's decision memory. Keeping the
mapping here means the assistant and the UI describe an outcome with the same words.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ChangeRequest, Decision, PlanVersion, Project, User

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


def is_supervisor_decision(decision: Decision) -> bool:
    if decision.subject_type == "supervisor_recommendation":
        return True
    constraints = decision.constraints_json if isinstance(decision.constraints_json, dict) else {}
    return "disposition" in constraints and isinstance(constraints.get("evidence"), dict)


def supervisor_decision_rows(db: Session, limit: int = 25) -> list[dict]:
    """Recent supervisor dispositions with their linked change and plan state."""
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
        if not is_supervisor_decision(decision):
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
    return items


def assistant_decision_memory(db: Session, limit: int = 8) -> list[dict]:
    """A compact, age-stamped slice of the decision log for the PM advisor.

    The assistant may say "you deferred this five days ago and the risk is still open"
    only if that fact is here; it never gets the full note history or another user's data.
    """
    now = datetime.now(timezone.utc)
    memory = []
    for row in supervisor_decision_rows(db, limit=limit):
        age_days = None
        if row["decided_at"]:
            try:
                decided = datetime.fromisoformat(row["decided_at"])
                if decided.tzinfo is None:
                    decided = decided.replace(tzinfo=timezone.utc)
                age_days = max((now - decided).days, 0)
            except ValueError:
                age_days = None
        memory.append({
            "age_days": age_days,
            "project_id": row["project_id"],
            "project_name": row["project_name"],
            "rule": row["rule"],
            "subject": row["subject"],
            "severity": row["severity"],
            "disposition": row["disposition"],
            "note": row["note"][:240],
            "outcome": row["outcome_label"],
            "change_status": row["change_status"],
        })
    return memory

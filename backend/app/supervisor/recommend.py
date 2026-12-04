"""Database-backed supervisor recommendations. Rules own facts; the LLM only phrases them."""
from datetime import date

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ExecutionEvent, PlanVersion, Project, ProjectMilestone, Risk, Task
from app.llm.runner import run_structured
from app.services.decisions import record_pm_decision
from app.services.portfolio import portfolio_resources
from app.supervisor.rules import evaluate_supervisor_rules


class _Wording(BaseModel):
    reason: str = Field(min_length=1)
    impact: str = Field(min_length=1)


class _WordingList(BaseModel):
    recommendations: list[_Wording]


def project_facts(db: Session, user, *, today=None) -> list[dict]:
    """Load all rule inputs from persisted project, plan, execution and resource data."""
    today = today or date.today()
    projects = list(db.scalars(select(Project).order_by(Project.id)))
    if not projects:
        return []
    ids = [p.id for p in projects]
    tasks = list(db.scalars(select(Task).where(Task.project_id.in_(ids), Task.review_status == "approved")))
    milestones = list(db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id.in_(ids))))
    events = list(db.scalars(select(ExecutionEvent).where(
        ExecutionEvent.project_id.in_(ids), ExecutionEvent.event_type.in_(("blocker", "blocker_note")))))
    risks = list(db.scalars(select(Risk).join(PlanVersion, PlanVersion.id == Risk.plan_version_id).where(
        Risk.project_id.in_(ids), Risk.status == "open", PlanVersion.status == "approved")))
    resources = portfolio_resources(db, user)["members"]
    result = []
    for p in projects:
        result.append({
            "id": p.id, "name": p.name, "status": p.status,
            "end_date": p.end_date.isoformat() if p.end_date else None,
            "tasks": [{"id": t.id, "milestone_id": t.milestone_id, "status": t.status,
                       "review_status": t.review_status, "end": t.end.isoformat() if t.end else None}
                      for t in tasks if t.project_id == p.id],
            "milestones": [{"id": m.id, "title": m.title, "due_date": m.due_date.isoformat() if m.due_date else None,
                            "status": m.status} for m in milestones if m.project_id == p.id],
            "risks": [{"id": r.id, "severity": r.severity, "status": r.status} for r in risks if r.project_id == p.id],
            "blockers": [{"id": e.id, "created_at": e.created_at, "status": "open"} for e in events if e.project_id == p.id],
            "members": [{"member_id": r["member_id"], "name": r["name"], "overallocated": r["overallocated"]}
                        for r in resources if r["project_id"] == p.id],
        })
    return result


def recommendations(db: Session, user, *, today=None) -> list[dict]:
    facts = project_facts(db, user, today=today)
    alerts = evaluate_supervisor_rules(facts, today=today)
    if not alerts:
        return []
    prompt = ("For each deterministic recommendation fact, write only a concise reason and impact. "
              "Do not add, remove, infer, or change facts. Preserve array order. Facts:\n"
              + str(alerts))
    run = run_structured(project_id=None, job_id=None, agent="supervisor_recommendations",
                         prompt_version="m8_b1_v1", messages=[{"role": "user", "content": prompt}],
                         schema=_WordingList, user_role="PM")
    wording = run.parsed.recommendations
    if len(wording) != len(alerts):
        raise ValueError("Supervisor wording count did not match deterministic recommendations")
    return [{**alert, "reason": words.reason, "impact": words.impact, "evidence": dict(alert)}
            for alert, words in zip(alerts, wording)]


def record_recommendation_decision(db: Session, *, project_id: int, recommendation: dict,
                                   decision: str, note: str, created_by: int):
    """Persist PM disposition only; this deliberately never applies a plan change."""
    evidence = recommendation.get("evidence")
    if not isinstance(evidence, dict) or evidence.get("project_id") != project_id:
        raise ValueError("Recommendation evidence must identify the requested project")
    return record_pm_decision(
        db, project_id, title=recommendation.get("rule", "Supervisor recommendation"),
        rationale=note or recommendation.get("reason", ""), chosen_option_key=decision,
        options=[{"evidence": evidence, "reason": recommendation.get("reason"),
                  "impact": recommendation.get("impact")}],
        constraints={"disposition": decision, "evidence": evidence},
        source_event_id=evidence.get("event_id"), created_by=created_by,
    )

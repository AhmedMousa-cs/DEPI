"""Deterministic project supervision from portfolio facts; no model calls."""
from datetime import date, datetime

DEFAULT_BLOCKER_DAYS = 3
DEFAULT_MILESTONE_DAYS = 7


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def evaluate_supervisor_rules(projects, *, today=None, blocker_days=DEFAULT_BLOCKER_DAYS,
                              milestone_days=DEFAULT_MILESTONE_DAYS):
    """Return stable alert dictionaries from portfolio facts."""
    today = today or date.today()
    alerts = []
    for p in projects:
        pid = p.get("id", p.get("project_id"))
        name = p.get("name", str(pid))
        if p.get("status") == "active" and p.get("end_date") and _date(p["end_date"]) < today:
            alerts.append({"rule": "project_delayed", "project_id": pid, "message": f"{name} is past its planned end date"})
        for risk in p.get("risks", []):
            if risk.get("status") == "open" and risk.get("severity") == "high":
                alerts.append({"rule": "open_high_risk", "project_id": pid, "risk_id": risk.get("id"), "message": f"{name} has an open high risk"})
        for event in p.get("blockers", []):
            created = _date(event.get("created_at"))
            age = (today - created).days if created else 0
            if event.get("status", "open") == "open" and age > blocker_days:
                alerts.append({"rule": "stale_blocker", "project_id": pid, "event_id": event.get("id"), "message": f"{name} has an open blocker for {age} days"})
        for member in p.get("members", []):
            if member.get("overallocated"):
                alerts.append({"rule": "person_overloaded", "project_id": pid, "member_id": member.get("member_id"), "message": f"{member.get('name', 'A person')} is overallocated across projects"})
        task_groups = {}
        for task in p.get("tasks", []):
            task_groups.setdefault(task.get("milestone_id"), []).append(task)
        for milestone in p.get("milestones", []):
            due = _date(milestone.get("due_date"))
            tasks = task_groups.get(milestone.get("id"), [])
            if (due and 0 <= (due - today).days <= milestone_days and milestone.get("status") != "completed"
                    and any(t.get("status") != "done" or t.get("review_status") != "approved" for t in tasks)):
                alerts.append({"rule": "milestone_unready", "project_id": pid, "milestone_id": milestone.get("id"), "message": f"{milestone.get('title', 'Milestone')} is near with unready tasks"})
    return sorted(alerts, key=lambda a: (a["project_id"] or 0, a["rule"], a.get("event_id") or a.get("risk_id") or a.get("milestone_id") or a.get("member_id") or 0))


def compute_project_health(project, *, today=None, blocker_days=DEFAULT_BLOCKER_DAYS,
                           milestone_days=DEFAULT_MILESTONE_DAYS):
    """Summarize deterministic alerts as green/yellow/red health."""
    alerts = evaluate_supervisor_rules([project], today=today, blocker_days=blocker_days,
                                      milestone_days=milestone_days)
    rules = {a["rule"] for a in alerts}
    health = "red" if rules & {"project_delayed", "open_high_risk", "stale_blocker"} else ("yellow" if alerts else "green")
    return {"health": health, "alerts": alerts, "health_reasons": [a["message"] for a in alerts]}

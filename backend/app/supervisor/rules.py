"""Deterministic project supervision from portfolio facts; no model calls."""
from datetime import date, datetime

DEFAULT_BLOCKER_DAYS = 3
DEFAULT_MILESTONE_DAYS = 7

RULE_SEVERITY = {
    "project_delayed": "high",
    "open_high_risk": "high",
    "stale_blocker": "medium",
    "person_overloaded": "medium",
    "milestone_unready": "medium",
}

RULE_ACTION = {
    "project_delayed": "Review the remaining work, then approve a change to the end date or resequence the tasks.",
    "open_high_risk": "Review the mitigation plan and decide whether to accept, reduce or escalate the risk.",
    "stale_blocker": "Ask the owner for an update or reassign the blocked task so work can resume.",
    "person_overloaded": "Rebalance the assigned tasks or extend the delivery window.",
    "milestone_unready": "Replan the milestone or confirm the remaining tasks can finish on time.",
}


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def _clean(value, fallback):
    if isinstance(value, str):
        value = value.strip()
    return value or fallback


def _short(value, limit=90):
    value = " ".join(str(value or "").split())
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def evaluate_supervisor_rules(projects, *, today=None, blocker_days=DEFAULT_BLOCKER_DAYS,
                              milestone_days=DEFAULT_MILESTONE_DAYS):
    """Return stable alert dictionaries with the facts behind each recommendation."""
    today = today or date.today()
    alerts = []
    for p in projects:
        pid = p.get("id", p.get("project_id"))
        name = p.get("name", str(pid))
        end = _date(p.get("end_date"))
        if p.get("status") == "active" and end and end < today:
            alerts.append({
                "rule": "project_delayed",
                "project_id": pid,
                "project_name": name,
                "severity": RULE_SEVERITY["project_delayed"],
                "subject": "Planned end date",
                "message": f"{name} is past its planned end date",
                "end_date": end.isoformat(),
                "days_overdue": (today - end).days,
                "suggested_action": RULE_ACTION["project_delayed"],
            })
        for risk in p.get("risks", []):
            if risk.get("status") == "open" and risk.get("severity") == "high":
                risk_title = _clean(risk.get("title"), f"Risk #{risk.get('id')}")
                alerts.append({
                    "rule": "open_high_risk",
                    "project_id": pid,
                    "project_name": name,
                    "severity": RULE_SEVERITY["open_high_risk"],
                    "subject": risk_title,
                    "risk_id": risk.get("id"),
                    "message": f"{name} has an open high risk",
                    "risk_title": risk_title,
                    "risk_severity": _clean(risk.get("severity"), "high"),
                    "risk_likelihood": _clean(risk.get("likelihood"), "not recorded"),
                    "risk_mitigation": _clean(risk.get("mitigation"), "No mitigation recorded"),
                    "suggested_action": RULE_ACTION["open_high_risk"],
                })
        for event in p.get("blockers", []):
            created = _date(event.get("created_at"))
            age = (today - created).days if created else 0
            if event.get("status", "open") == "open" and age > blocker_days:
                summary = _clean(event.get("summary") or event.get("raw_text"), "Open blocker")
                task_title = _clean(event.get("task_title"), "Not linked to a task")
                alerts.append({
                    "rule": "stale_blocker",
                    "project_id": pid,
                    "project_name": name,
                    "severity": RULE_SEVERITY["stale_blocker"],
                    "subject": _short(task_title if task_title != "Not linked to a task" else summary),
                    "event_id": event.get("id"),
                    "message": f"{name} has an open blocker for {age} days",
                    "age_days": age,
                    "blocker_summary": summary,
                    "task_id": event.get("target_task_id") or event.get("task_id"),
                    "task_title": task_title,
                    "suggested_action": RULE_ACTION["stale_blocker"],
                })
        for member in p.get("members", []):
            if member.get("overallocated"):
                member_name = _clean(member.get("name"), "A person")
                capacity = float(member.get("capacity_hours_per_week") or 0)
                hours = float(member.get("hours_per_week") or 0)
                total = float(member.get("total_hours_per_week") or hours)
                utilization = member.get("utilization_pct")
                if utilization is None and capacity > 0:
                    utilization = round(100 * total / capacity)
                alerts.append({
                    "rule": "person_overloaded",
                    "project_id": pid,
                    "project_name": name,
                    "severity": RULE_SEVERITY["person_overloaded"],
                    "subject": member_name,
                    "member_id": member.get("member_id"),
                    "message": f"{member_name} is overallocated across projects",
                    "member_name": member_name,
                    "hours_per_week": round(hours, 1),
                    "capacity_hours_per_week": round(capacity, 1),
                    "total_hours_per_week": round(total, 1),
                    "utilization_pct": utilization,
                    "projects": member.get("projects") or [name],
                    "suggested_action": RULE_ACTION["person_overloaded"],
                })
        task_groups = {}
        for task in p.get("tasks", []):
            task_groups.setdefault(task.get("milestone_id"), []).append(task)
        for milestone in p.get("milestones", []):
            due = _date(milestone.get("due_date"))
            tasks = task_groups.get(milestone.get("id"), [])
            unready = [t for t in tasks
                       if t.get("status") != "done" or t.get("review_status") != "approved"]
            if (due and 0 <= (due - today).days <= milestone_days
                    and milestone.get("status") != "completed" and unready):
                title = _clean(milestone.get("title"), "Milestone")
                alerts.append({
                    "rule": "milestone_unready",
                    "project_id": pid,
                    "project_name": name,
                    "severity": RULE_SEVERITY["milestone_unready"],
                    "subject": title,
                    "milestone_id": milestone.get("id"),
                    "message": f"{title} is near with unready tasks",
                    "milestone_title": title,
                    "due_date": due.isoformat(),
                    "days_left": (due - today).days,
                    "unready_tasks": [{
                        "id": t.get("id"),
                        "title": _clean(t.get("title"), f"Task #{t.get('id')}"),
                        "status": t.get("status") or "todo",
                    } for t in unready],
                    "suggested_action": RULE_ACTION["milestone_unready"],
                })
    return sorted(alerts, key=lambda a: (a["project_id"] or 0, a["rule"],
                                         a.get("event_id") or a.get("risk_id") or a.get("milestone_id") or a.get("member_id") or 0))


def compute_project_health(project, *, today=None, blocker_days=DEFAULT_BLOCKER_DAYS,
                           milestone_days=DEFAULT_MILESTONE_DAYS):
    """Summarize deterministic alerts as green/yellow/red health."""
    alerts = evaluate_supervisor_rules([project], today=today, blocker_days=blocker_days,
                                       milestone_days=milestone_days)
    rules = {a["rule"] for a in alerts}
    health = "red" if rules & {"project_delayed", "open_high_risk", "stale_blocker"} else ("yellow" if alerts else "green")
    return {"health": health, "alerts": alerts, "health_reasons": [a["message"] for a in alerts]}

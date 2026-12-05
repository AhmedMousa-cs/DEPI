from datetime import date

import pytest

from app.supervisor.rules import compute_project_health, evaluate_supervisor_rules

TODAY = date(2026, 12, 4)


@pytest.mark.parametrize("project,rule", [
    ({"id": 1, "name": "P", "status": "active", "end_date": "2026-12-03"}, "project_delayed"),
    ({"id": 1, "status": "active", "end_date": "2026-12-05"}, None),
    ({"id": 1, "risks": [{"id": 2, "status": "open", "severity": "high"}]}, "open_high_risk"),
    ({"id": 1, "risks": [{"status": "dismissed", "severity": "high"}]}, None),
    ({"id": 1, "blockers": [{"id": 3, "created_at": "2026-11-30"}]}, "stale_blocker"),
    ({"id": 1, "blockers": [{"created_at": "2026-12-01"}]}, None),
    ({"id": 1, "members": [{"member_id": 4, "overallocated": True}]}, "person_overloaded"),
    ({"id": 1, "members": [{"member_id": 4, "overallocated": False}]}, None),
    ({"id": 1, "milestones": [{"id": 5, "title": "M", "due_date": "2026-12-08"}],
      "tasks": [{"milestone_id": 5, "status": "todo", "review_status": "approved"}]}, "milestone_unready"),
    ({"id": 1, "milestones": [{"id": 5, "due_date": "2026-12-08"}],
      "tasks": [{"milestone_id": 5, "status": "done", "review_status": "approved"}]}, None),
])
def test_supervisor_rule_fires_or_stays_silent(project, rule):
    alerts = evaluate_supervisor_rules([project], today=TODAY)
    assert (rule in {a["rule"] for a in alerts}) if rule else not alerts


def test_alerts_expose_labeled_evidence_and_next_action():
    project = {
        "id": 1,
        "name": "Atlas",
        "status": "active",
        "end_date": "2026-12-03",
        "risks": [{"id": 2, "title": "Vendor delay", "status": "open", "severity": "high",
                   "likelihood": "likely", "mitigation": "Order the alternate part"}],
        "blockers": [{"id": 3, "created_at": "2026-11-30", "summary": "API credentials missing",
                      "target_task_id": 9, "task_title": "Connect the API"}],
        "members": [{"member_id": 4, "name": "Omar Hassan", "overallocated": True,
                     "hours_per_week": 24, "capacity_hours_per_week": 40,
                     "total_hours_per_week": 52, "utilization_pct": 130,
                     "projects": ["Atlas", "Beta"]}],
        "milestones": [{"id": 5, "title": "Beta launch", "due_date": "2026-12-08"}],
        "tasks": [{"id": 9, "title": "Connect the API", "milestone_id": 5,
                   "status": "todo", "review_status": "approved"}],
    }

    alerts = {a["rule"]: a for a in evaluate_supervisor_rules([project], today=TODAY)}

    delayed = alerts["project_delayed"]
    assert delayed["project_name"] == "Atlas"
    assert delayed["severity"] == "high"
    assert delayed["subject"] == "Planned end date"
    assert delayed["end_date"] == "2026-12-03"
    assert delayed["days_overdue"] == 1
    assert delayed["suggested_action"]

    risk = alerts["open_high_risk"]
    assert risk["risk_title"] == "Vendor delay"
    assert risk["risk_likelihood"] == "likely"
    assert risk["risk_mitigation"] == "Order the alternate part"
    assert risk["severity"] == "high"

    blocker = alerts["stale_blocker"]
    assert blocker["subject"] == "Connect the API"
    assert blocker["age_days"] == 4
    assert blocker["blocker_summary"] == "API credentials missing"
    assert blocker["task_id"] == 9

    overload = alerts["person_overloaded"]
    assert overload["member_name"] == "Omar Hassan"
    assert overload["hours_per_week"] == 24
    assert overload["total_hours_per_week"] == 52
    assert overload["utilization_pct"] == 130
    assert overload["projects"] == ["Atlas", "Beta"]

    milestone = alerts["milestone_unready"]
    assert milestone["milestone_title"] == "Beta launch"
    assert milestone["due_date"] == "2026-12-08"
    assert milestone["days_left"] == 4
    assert milestone["unready_tasks"][0]["title"] == "Connect the API"


def test_blocker_threshold_is_configurable():
    p = {"id": 1, "blockers": [{"created_at": "2026-11-30"}]}
    assert evaluate_supervisor_rules([p], today=TODAY, blocker_days=5) == []


def test_compute_project_health_aggregates_alert_severity():
    assert compute_project_health({"id": 1}, today=TODAY)["health"] == "green"
    assert compute_project_health({"id": 1, "members": [{"overallocated": True}]}, today=TODAY)["health"] == "yellow"

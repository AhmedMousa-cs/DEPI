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


def test_blocker_threshold_is_configurable():
    p = {"id": 1, "blockers": [{"created_at": "2026-11-30"}]}
    assert evaluate_supervisor_rules([p], today=TODAY, blocker_days=5) == []


def test_compute_project_health_aggregates_alert_severity():
    assert compute_project_health({"id": 1}, today=TODAY)["health"] == "green"
    assert compute_project_health({"id": 1, "members": [{"overallocated": True}]}, today=TODAY)["health"] == "yellow"

"""A blocker is resolved by the task leaving "blocked"; the supervisor must stop alerting."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import ExecutionEvent, User
from app.db.session import SessionLocal
from app.supervisor.recommend import project_facts
from app.supervisor.rules import evaluate_supervisor_rules
from helpers import client, make_project, pm_headers
from test_portfolio_api import _seed_story_task


def _pm_user(db):
    return db.scalar(select(User).where(User.email == "pm@nexus.test"))


def _stale_blocker_alert_ids(db, project_id: int) -> set[int]:
    alerts = evaluate_supervisor_rules(project_facts(db, _pm_user(db)))
    return {
        a["event_id"]
        for a in alerts
        if a["rule"] == "stale_blocker" and a["project_id"] == project_id
    }


def test_resolved_blocker_stops_triggering_stale_blocker_rule():
    pm = pm_headers()
    pid = make_project(pm)["id"]
    tid = _seed_story_task(pid, "Blocked task", estimate=8, status="blocked")

    with SessionLocal() as s:
        event = ExecutionEvent(
            project_id=pid,
            raw_text="Clinic records API is down; integration work is stopped.",
            summary="Blocked on the clinic records API",
            category="blocker",
            event_type="blocker",
            severity="high",
            confidence=1.0,
            target_task_id=tid,
            created_by="pm@nexus.test",
            created_at=datetime.now(timezone.utc) - timedelta(days=5),
        )
        s.add(event)
        s.commit()
        event_id = event.id

    with SessionLocal() as s:
        assert event_id in _stale_blocker_alert_ids(s, pid)

    # The task leaves "blocked": the blocker is resolved and the alert disappears.
    r = client.patch(f"/projects/{pid}/tasks/{tid}/progress",
                     json={"status": "in_progress", "progress_pct": 10}, headers=pm)
    assert r.status_code == 200, r.text

    with SessionLocal() as s:
        resolved = s.get(ExecutionEvent, event_id)
        assert resolved.resolved_at is not None
        assert resolved.resolved_by == "pm@nexus.test"
        assert event_id not in _stale_blocker_alert_ids(s, pid)


def test_progress_update_on_a_task_that_was_not_blocked_resolves_nothing():
    pm = pm_headers()
    pid = make_project(pm)["id"]
    tid = _seed_story_task(pid, "Running task", estimate=8, status="in_progress")

    with SessionLocal() as s:
        event = ExecutionEvent(
            project_id=pid, raw_text="Old blocker note", summary="Old blocker",
            category="blocker", event_type="blocker_note", severity="high", confidence=1.0,
            target_task_id=tid, created_by="pm@nexus.test",
            created_at=datetime.now(timezone.utc) - timedelta(days=5),
        )
        s.add(event)
        s.commit()
        event_id = event.id

    r = client.patch(f"/projects/{pid}/tasks/{tid}/progress",
                     json={"status": "done"}, headers=pm)
    assert r.status_code == 200, r.text
    with SessionLocal() as s:
        assert s.get(ExecutionEvent, event_id).resolved_at is None

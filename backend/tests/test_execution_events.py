"""Tests for execution events API, RBAC, interpretation, and conversion to change requests."""
from datetime import date, timedelta
import pytest

from app.db.models import ChangeRequest, ExecutionEvent, Task
from app.db.session import SessionLocal
from helpers import assign_tl, client, make_project, pm_headers, tl_headers
from test_portfolio_api import _seed_story_task

TODAY = date.today()


def test_rbac_event_posting_and_listing(monkeypatch):
    pm = pm_headers()
    pid = make_project(pm)["id"]
    unassigned_pid = make_project(pm)["id"]

    # Unassigned user / no token
    r = client.post(f"/projects/{pid}/events", json={"raw_text": "Progress note test"}, headers=tl_headers())
    assert r.status_code == 403

    # Assign team leader to pid
    assign_tl(pid)
    tl = tl_headers()

    # Team leader assigned can post and list events
    r = client.post(f"/projects/{pid}/events", json={"raw_text": "Team leader posting progress update"}, headers=tl)
    assert r.status_code == 201, r.text
    event_id = r.json()["id"]

    r_list = client.get(f"/projects/{pid}/events", headers=tl)
    assert r_list.status_code == 200
    events = r_list.json()
    assert any(e["id"] == event_id for e in events)

    # TL cannot post/list on unassigned project
    assert client.post(f"/projects/{unassigned_pid}/events", json={"raw_text": "Unauthorized"}, headers=tl).status_code == 403
    assert client.get(f"/projects/{unassigned_pid}/events", headers=tl).status_code == 403


def test_event_types_structured_fallback_and_blocked_status(monkeypatch):
    pm = pm_headers()
    pid = make_project(pm)["id"]
    tid = _seed_story_task(pid, "Feature implementation", estimate=10, start=TODAY, end=TODAY + timedelta(days=5))

    with SessionLocal() as s:
        t = s.get(Task, tid)
        t.progress_pct = 45
        s.commit()

    # Post blocker_note with fallback/structured parsing
    r = client.post(
        f"/projects/{pid}/events",
        json={
            "raw_text": "Blocked due to missing API spec from vendor",
            "target_task_id": tid,
            "event_type": "blocker_note",
            "confidence": 0.95,
            "evidence": ["vendor delay email"],
        },
        headers=pm,
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["event_type"] == "blocker_note"
    assert data["confidence"] == 0.95
    assert data["evidence"] == ["vendor delay email"]
    assert data["target_task_id"] == tid

    # Verify task status is blocked and progress_pct is preserved (45)
    with SessionLocal() as s:
        t = s.get(Task, tid)
        assert t.status == "blocked"
        assert t.progress_pct == 45

    # Test other event types: progress and completion_claim
    r_prog = client.post(
        f"/projects/{pid}/events",
        json={"raw_text": "Made steady progress on frontend components", "target_task_id": tid, "event_type": "progress"},
        headers=pm,
    )
    assert r_prog.status_code == 201
    assert r_prog.json()["event_type"] == "progress"

    r_comp = client.post(
        f"/projects/{pid}/events",
        json={"raw_text": "Claiming completion of frontend integration", "target_task_id": tid, "event_type": "completion_claim"},
        headers=pm,
    )
    assert r_comp.status_code == 201
    assert r_comp.json()["event_type"] == "completion_claim"


def test_convert_event_to_change_request_and_rbac(monkeypatch):
    pm = pm_headers()
    pid = make_project(pm)["id"]
    tid = _seed_story_task(pid, "Database migration", estimate=16, start=TODAY, end=TODAY + timedelta(days=4))
    assign_tl(pid)
    tl = tl_headers()

    # Post event
    r_ev = client.post(
        f"/projects/{pid}/events",
        json={"raw_text": "Blocked on DB migration schema conflict", "target_task_id": tid, "event_type": "blocker_note"},
        headers=pm,
    )
    assert r_ev.status_code == 201
    event_id = r_ev.json()["id"]

    # Team leader cannot convert event to change request (403)
    r_conv_tl = client.post(
        f"/projects/{pid}/events/{event_id}/convert-to-change",
        json={"estimate_hours": 24.0, "reason": "Need more time for schema migration"},
        headers=tl,
    )
    assert r_conv_tl.status_code == 403

    # PM can convert event to change request
    r_conv = client.post(
        f"/projects/{pid}/events/{event_id}/convert-to-change",
        json={"estimate_hours": 24.0, "reason": "Need more time for schema migration"},
        headers=pm,
    )
    assert r_conv.status_code == 201, r.text
    cr_data = r_conv.json()
    assert cr_data["id"] is not None
    cr_id = cr_data["id"]

    # Verify change request is created and linked/associated properly
    with SessionLocal() as s:
        cr = s.get(ChangeRequest, cr_id)
        assert cr is not None
        assert cr.target_task_id == tid



def test_team_leader_task_list_is_published_plan_only():
    """The Updates tab needs a task list, but a team leader must never see unreviewed drafts."""
    pm = pm_headers()
    pid = make_project(pm)["id"]
    foreign_pid = make_project(pm)["id"]
    assign_tl(pid)

    approved_id = _seed_story_task(pid, "Approved task", estimate=4, review="approved")
    draft_id = _seed_story_task(pid, "Unreviewed draft task", estimate=4, review="draft")

    tl = tl_headers()

    # The PM still sees the full working set, drafts included.
    r_pm = client.get(f"/projects/{pid}/tasks", headers=pm)
    assert r_pm.status_code == 200, r_pm.text
    assert {t["id"] for t in r_pm.json()} == {approved_id, draft_id}

    # The team leader sees the published plan only.
    r_tl = client.get(f"/projects/{pid}/tasks", headers=tl)
    assert r_tl.status_code == 200, r_tl.text
    assert [t["id"] for t in r_tl.json()] == [approved_id]

    # Asking for the draft explicitly does not widen the scope.
    r_tl_draft = client.get(f"/projects/{pid}/tasks?review_status=draft", headers=tl)
    assert r_tl_draft.status_code == 200, r_tl_draft.text
    assert r_tl_draft.json() == []

    # A project the team leader does not belong to is forbidden, not empty.
    r_foreign = client.get(f"/projects/{foreign_pid}/tasks", headers=tl)
    assert r_foreign.status_code == 403, r_foreign.text

    # Anonymous access is rejected before any scoping happens.
    assert client.get(f"/projects/{pid}/tasks").status_code == 401

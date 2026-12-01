"""Tests for PR 2B Invalidation, Automatic Rebuild, Milestones, and Task Locking."""
from datetime import date, timedelta
import pytest
from sqlalchemy import select

from app.db.models import PlanVersion, Task
from app.db.session import SessionLocal
from app.services.rebuild import route_stage_invalidation, execute_selective_rebuild
from helpers import client, make_project, pm_headers
from test_portfolio_api import _seed_story_task

TODAY = date.today()


def test_route_stage_invalidation_matrix():
    assert route_stage_invalidation("new_source") == "planning"
    assert route_stage_invalidation("requirement_change") == "planning"
    assert route_stage_invalidation("estimate") == "scheduling"
    assert route_stage_invalidation("dependency") == "scheduling"
    assert route_stage_invalidation("capacity") == "scheduling"
    assert route_stage_invalidation("progress", is_critical=False, is_delayed=False) == "reporting"
    assert route_stage_invalidation("progress", is_critical=True) == "scheduling"
    assert route_stage_invalidation("progress", is_delayed=True) == "scheduling"
    assert route_stage_invalidation("blocker", is_critical=False, is_delayed=False) == "reporting"
    assert route_stage_invalidation("blocker", is_critical=True) == "scheduling"
    assert route_stage_invalidation("risk_closed") == "reporting"
    assert route_stage_invalidation("unknown") == "scheduling"


def test_idempotency_and_stale_job_protection():
    pm = pm_headers()
    pid1 = make_project(pm)["id"]

    res1 = client.post(f"/projects/{pid1}/rebuild", json={"trigger_type": "estimate", "input_revision": "rev-001"}, headers=pm)
    assert res1.status_code == 201, res1.text
    run1_id = res1.json()["id"]

    res2 = client.post(f"/projects/{pid1}/rebuild", json={"trigger_type": "estimate", "input_revision": "rev-001"}, headers=pm)
    assert res2.status_code == 201, res2.text
    assert res2.json()["id"] == run1_id

    pid2 = make_project(pm)["id"]
    res3 = client.post(f"/projects/{pid2}/rebuild", json={"trigger_type": "estimate", "input_revision": "rev-002"}, headers=pm)
    assert res3.status_code == 201, res3.text
    assert res3.json()["id"] != run1_id


def test_selective_rebuild_execution_facts_and_risk_only():
    pm = pm_headers()
    pid = make_project(pm)["id"]
    _seed_story_task(pid, "T1", estimate=10, start=TODAY, end=TODAY + timedelta(days=2))
    _seed_story_task(pid, "T2", estimate=10, start=TODAY, end=TODAY + timedelta(days=2))

    with SessionLocal() as db:
        tasks = db.scalars(select(Task).where(Task.project_id == pid)).all()
        if len(tasks) >= 2:
            tasks[0].status = "done"
            tasks[0].progress_pct = 100
            tasks[0].is_locked = True
            tasks[1].status = "blocked"
            tasks[1].progress_pct = 30
            tasks[1].is_locked = False
            db.commit()

        run = execute_selective_rebuild(db, project_id=pid, trigger_type="dependency", input_revision="rev-r1", risk_only=True)
        assert run.status == "completed"
        assert run.risk_only is True
        summary = run.summary_json
        assert summary["total_tasks"] == 2
        assert summary["completed_count"] == 1
        assert summary["blocked_count"] == 1
        assert summary["locked_count"] == 1

        draft_v = db.scalars(select(PlanVersion).where(PlanVersion.project_id == pid, PlanVersion.status == "draft")).first()
        assert draft_v is not None


def test_milestones_crud_and_task_linking_api():
    pm = pm_headers()
    pid = make_project(pm)["id"]
    due = (TODAY + timedelta(days=14)).isoformat()

    res = client.post(f"/projects/{pid}/milestones", json={"title": "Launch", "due_date": due}, headers=pm)
    assert res.status_code == 201, res.text
    ms_id = res.json()["id"]

    res_list = client.get(f"/projects/{pid}/milestones", headers=pm)
    assert res_list.status_code == 200
    assert len(res_list.json()) == 1

    tid = _seed_story_task(pid, "Linked Task", estimate=8, start=TODAY, end=TODAY + timedelta(days=3))

    res_lock = client.patch(f"/projects/{pid}/tasks/{tid}/lock", json={"is_locked": True, "milestone_id": ms_id}, headers=pm)
    assert res_lock.status_code == 200, res_lock.text
    assert res_lock.json()["is_locked"] is True

    res_rebuild = client.post(f"/projects/{pid}/rebuild", json={"trigger_type": "new_source", "input_revision": "rev-api-1", "risk_only": False}, headers=pm)
    assert res_rebuild.status_code == 201, res_rebuild.text
    assert res_rebuild.json()["earliest_stage"] == "planning"

    res_runs = client.get(f"/projects/{pid}/rebuild-runs", headers=pm)
    assert res_runs.status_code == 200
    assert len(res_runs.json()) >= 1



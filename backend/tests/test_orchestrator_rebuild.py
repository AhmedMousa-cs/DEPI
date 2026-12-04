"""Unified rebuild routing and locked-window behavior against nexus_test."""
from datetime import date

import pytest
from sqlalchemy import func, select

import app.services.job_handlers  # noqa: F401
from app.db.models import Job, PlanVersion, Project, StaleMarker, Task
from app.db.session import SessionLocal
from app.orchestrator.checkpoints import postgres_checkpointer
from app.orchestrator import unified_graph
from app.services import agent3_job
from app.services.jobs import process_one
from app.services.plan_versions import create_draft_version
from helpers import client, make_project, pm_headers
from plan_helpers import build_draft_snapshot, seed_plan_data

_PROJECT_IDS = []


@pytest.fixture(autouse=True)
def _delete_test_threads_after_each_case():
    _PROJECT_IDS.clear()
    yield
    with postgres_checkpointer() as saver:
        for project_id in _PROJECT_IDS:
            saver.delete_thread(f"project:{project_id}")


def _active_project_with_plan():
    pm = pm_headers()
    project_id = make_project(pm)["id"]
    _PROJECT_IDS.append(project_id)
    seed = seed_plan_data(project_id)
    _inputs, baseline = build_draft_snapshot(project_id, start=date(2026, 11, 16))
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        project.status = "active"
        db.add(PlanVersion(project_id=project_id, version=1, status="approved", snapshot=baseline,
                           base_version=None, diff_from_prev={"initial": True}, created_by="test"))
        db.commit()
    return project_id, seed, baseline


@pytest.mark.parametrize(
    ("start_stage", "expected_calls"),
    [
        ("extraction", ["extraction", "planning", "scheduling", "risk"]),
        ("planning", ["planning", "scheduling", "risk"]),
        ("scheduling", ["scheduling", "risk"]),
        ("risk", ["risk"]),
    ],
)
def test_rebuild_starts_at_earliest_stale_stage_and_creates_one_diff_draft(
    monkeypatch, start_stage, expected_calls
):
    project_id, _seed, baseline = _active_project_with_plan()
    with SessionLocal() as db:
        db.add(StaleMarker(project_id=project_id, stage=start_stage, reason="test invalidation"))
        db.commit()

    response = client.post(f"/projects/{project_id}/orchestrator/rebuild", headers=pm_headers())
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    calls = []

    def extraction(_ctx, _params, **_kwargs):
        calls.append("extraction")
        return "requirements_drafted:0"

    def planning(_ctx, _params):
        calls.append("planning")
        return "stories_drafted:0;tasks_drafted:0"

    def scheduling(_ctx, params, *, enqueue_agent4_review=True):
        calls.append("scheduling")
        _inputs, snapshot = build_draft_snapshot(project_id, start=date(2026, 12, 2))
        with SessionLocal() as db:
            create_draft_version(db, project_id=project_id, snapshot=snapshot, created_by="orchestrator",
                                 origin_key=params["origin_key"])
            db.commit()
        return "version:2"

    def risk(_ctx, params, *, open_plan_gate=True):
        calls.append("risk")
        with SessionLocal() as db:
            pv = db.scalar(select(PlanVersion).where(
                PlanVersion.project_id == project_id, PlanVersion.version == params["version"]
            ))
            pv.snapshot = {**pv.snapshot, "review": {"verdict": "ready", "source": "mock"}}
            db.commit()
        return f"version:{params['version']};verdict:ready;risks:0"

    monkeypatch.setattr(unified_graph, "run_agent1_extract_stage", extraction)
    monkeypatch.setattr(unified_graph, "run_agent2_plan_stage", planning)
    monkeypatch.setattr(unified_graph, "run_agent3_schedule_stage", scheduling)
    monkeypatch.setattr(unified_graph, "run_agent4_review_stage", risk)

    assert process_one()
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        assert job.status == "waiting_for_pm" and job.current_stage == "plan_gate"
        assert job.params["start_stage"] == start_stage
        drafts = db.scalars(select(PlanVersion).where(
            PlanVersion.project_id == project_id, PlanVersion.status == "draft"
        )).all()
        assert len(drafts) == 1
        assert drafts[0].base_version == 1
        assert drafts[0].diff_from_prev is not None
        assert db.scalar(select(func.count()).select_from(StaleMarker).where(
            StaleMarker.project_id == project_id, StaleMarker.resolved_at.is_(None)
        )) == 1
        if start_stage == "risk":
            assert drafts[0].snapshot == {**baseline, "review": {"verdict": "ready", "source": "mock"}}
    assert calls == expected_calls


def test_rebuild_chooses_the_earliest_stage_across_markers_and_blocks_second_open_draft():
    project_id, _seed, snapshot = _active_project_with_plan()
    with SessionLocal() as db:
        db.add_all([
            StaleMarker(project_id=project_id, stage="risk", reason="risk changed"),
            StaleMarker(project_id=project_id, stage="planning", reason="scope changed"),
        ])
        db.commit()

    response = client.post(f"/projects/{project_id}/orchestrator/rebuild", headers=pm_headers())
    assert response.status_code == 202, response.text
    with SessionLocal() as db:
        queued = db.get(Job, response.json()["id"])
        assert queued.params["start_stage"] == "planning"
    blocked = client.post(f"/projects/{project_id}/orchestrator/rebuild", headers=pm_headers())
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "orchestrator_active"

    # Once no job is active, an open plan draft still blocks a second rebuild.
    with SessionLocal() as db:
        job = db.scalar(select(Job).where(Job.project_id == project_id, Job.type == "orchestrator.run"))
        job.status = "done"
        create_draft_version(db, project_id=project_id, snapshot=snapshot, created_by="test")
        db.commit()
    blocked = client.post(f"/projects/{project_id}/orchestrator/rebuild", headers=pm_headers())
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "draft_pending"


def test_unified_rebuild_pins_pm_locked_and_in_flight_windows():
    project_id, seed, baseline = _active_project_with_plan()
    locked_id = seed["task_ids"][0]
    locked = next(task for task in baseline["tasks"] if task["id"] == locked_id)
    with SessionLocal() as db:
        task = db.get(Task, locked_id)
        task.is_locked = True
        task.start = date.fromisoformat(locked["start"])
        task.end = date.fromisoformat(locked["end"])
        task.progress_pct = 40
        task.status = "in_progress"
        overrides = {locked_id: {"task_id": locked_id, "duration_days": 99}}
        fixed_dates = {}
        agent3_job._pin_rebuild_windows(db, project_id, baseline, set(seed["task_ids"]), overrides, fixed_dates)
        assert fixed_dates[locked_id] == {"task_id": locked_id, "start": locked["start"], "end": locked["end"]}
        assert locked_id not in overrides

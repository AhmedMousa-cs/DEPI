"""Unified graph flow with fake stages and real PostgresSaver/job persistence."""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

import app.services.job_handlers  # noqa: F401
from app.db.models import Job, PlanVersion, Project, Requirement, StaleMarker, Task, UserStory
from app.db.session import SessionLocal
from app.orchestrator.checkpoints import postgres_checkpointer
from app.orchestrator.unified_graph import OrchestratorRunner
from app.orchestrator.unified_state import OrchestratorState
from app.orchestrator import unified_graph
from app.services.jobs import (
    JobContext,
    process_one,
    utcnow,
)
from helpers import client, make_project, pm_headers


def _job(project_id: int, run_id: str, thread_id: str) -> int:
    with SessionLocal() as db:
        job = Job(
            project_id=project_id,
            type="orchestrator.run",
            params={"run_id": run_id, "mode": "initial", "start_stage": "extraction",
                    "analyze_coverage": False, "rules_only": True, "_thread_id": thread_id},
        )
        db.add(job)
        db.commit()
        return job.id


def _job_row(job_id: int) -> Job:
    with SessionLocal() as db:
        return db.get(Job, job_id)


def test_unified_graph_parks_and_resumes_through_both_gates(monkeypatch):
    project_id = make_project(pm_headers())["id"]
    run_id, thread_id = uuid4().hex, f"orchestrator-test:{uuid4().hex}"

    def fake_extraction(ctx, params, **kwargs):
        with SessionLocal() as db:
            db.add(Requirement(
                project_id=project_id, type="functional", text="Online booking", status="draft",
                quote_verified=True, confidence=0.9, created_by_agent="agent1_extract",
            ))
            db.commit()
        return "requirements_drafted:1"

    def fake_planning(ctx, params):
        with SessionLocal() as db:
            req = db.scalar(select(Requirement).where(Requirement.project_id == project_id))
            story = UserStory(project_id=project_id, requirement_id=req.id, text="Patients can book online",
                              acceptance_criteria=["Booking is confirmed"], confidence=0.9)
            db.add(story)
            db.flush()
            db.add(Task(project_id=project_id, story_id=story.id, title="Build booking", estimate_hours=8,
                        confidence=0.9, review_status="draft"))
            db.commit()
        return "stories_drafted:1;tasks_drafted:1"

    def fake_scheduling(ctx, params, *, enqueue_agent4_review=True):
        with SessionLocal() as db:
            task = db.scalar(select(Task).where(Task.project_id == project_id))
            db.add(PlanVersion(
                project_id=project_id, version=1, status="draft", created_by="orchestrator",
                origin_key=params["origin_key"],
                snapshot={"tasks": [{"id": task.id}], "schedule": {"project_end": "2026-12-17"},
                          "risks": [], "conflicts": []},
            ))
            db.commit()
        return "version:1"

    def fake_risk(ctx, params, *, open_plan_gate=True):
        with SessionLocal() as db:
            pv = db.scalar(select(PlanVersion).where(PlanVersion.project_id == project_id))
            pv.snapshot = {**pv.snapshot, "review": {"verdict": "ready", "source": "fake"}}
            db.commit()
        return "version:1;verdict:ready;risks:0"

    monkeypatch.setattr(unified_graph, "run_agent1_extract_stage", fake_extraction)
    monkeypatch.setattr(unified_graph, "run_agent2_plan_stage", fake_planning)
    monkeypatch.setattr(unified_graph, "run_agent3_schedule_stage", fake_scheduling)
    monkeypatch.setattr(unified_graph, "run_agent4_review_stage", fake_risk)

    job_id = _job(project_id, run_id, thread_id)
    assert process_one()
    job = _job_row(job_id)
    assert job.status == "waiting_for_pm" and job.current_stage == "scope_gate"
    pm = pm_headers()
    req = client.get(f"/projects/{project_id}/requirements", headers=pm).json()[0]
    assert client.post(f"/projects/{project_id}/requirements/{req['id']}/decision",
                       json={"decision": "approved"}, headers=pm).status_code == 200
    scope = client.post(f"/projects/{project_id}/scope/approve", json={}, headers=pm)
    assert scope.status_code == 200, scope.text
    assert _job_row(job_id).status == "queued"

    assert process_one()
    job = _job_row(job_id)
    assert job.status == "waiting_for_pm" and job.current_stage == "planning_review"
    story = client.get(f"/projects/{project_id}/stories", headers=pm).json()[0]
    task = client.get(f"/projects/{project_id}/tasks", headers=pm).json()[0]
    assert client.post(f"/projects/{project_id}/stories/{story['id']}/decision",
                       json={"decision": "approved"}, headers=pm).status_code == 200
    assert _job_row(job_id).status == "waiting_for_pm"
    assert client.post(f"/projects/{project_id}/tasks/{task['id']}/decision",
                       json={"decision": "approved"}, headers=pm).status_code == 200
    assert _job_row(job_id).status == "queued"

    assert process_one()
    job = _job_row(job_id)
    assert job.status == "waiting_for_pm" and job.current_stage == "plan_gate"
    with SessionLocal() as db:
        pv = db.scalar(select(PlanVersion).where(PlanVersion.project_id == project_id))
        version = pv.version
    rejected = client.post(f"/projects/{project_id}/plan/versions/{version}/reject",
                          json={"comment": "not ready"}, headers=pm)
    assert rejected.status_code == 200, rejected.text
    assert _job_row(job_id).status == "queued"

    assert process_one()
    job = _job_row(job_id)
    assert job.status == "done" and job.result_ref == "plan_rejected"
    assert job.resume_payload is None
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        assert project.status == "planning"
        assert db.scalar(select(PlanVersion.status).where(PlanVersion.project_id == project_id)) == "rejected"
        assert db.scalar(select(StaleMarker.id).where(StaleMarker.project_id == project_id)) is None

    # A fresh graph instance sees the same completed persisted thread and only execution identifiers.
    params = {"project_id": project_id, "run_id": run_id, "mode": "initial", "_thread_id": thread_id}
    with postgres_checkpointer() as saver:
        runner = OrchestratorRunner(saver, JobContext(job_id, utcnow() + timedelta(seconds=60)), params,
                                    thread_id=thread_id)
        state = runner._graph.get_state(runner._config(project_id)).values
        assert set(state).issubset(OrchestratorState.__annotations__)
        assert not {"requirements", "tasks", "risks", "input_text"}.intersection(state)

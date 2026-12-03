"""Unified graph flow with fake stages and real PostgresSaver/job persistence."""
from datetime import date, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

import app.services.job_handlers  # noqa: F401
from app.agents import agent2_plan
from app.config import settings
from app.db.models import Job, PlanVersion, Project, Requirement, StaleMarker, Task, TeamMember, UserStory
from app.db.session import SessionLocal
from app.orchestrator.checkpoints import postgres_checkpointer
from app.orchestrator.unified_graph import OrchestratorRunner
from app.orchestrator.unified_state import OrchestratorState
from app.orchestrator import unified_graph
from app.schemas.planning import PlanningOutput
from app.services.agent2_job import run_agent2_plan_stage
from app.services.jobs import (
    JobContext,
    process_one,
    utcnow,
)
from app.services.plan_versions import create_draft_version
from helpers import assign_tl, client, make_project, pm_headers, tl_headers
from plan_helpers import build_draft_snapshot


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


@pytest.mark.parametrize("plan_decision", ["approved", "rejected"])
def test_unified_graph_parks_and_resumes_through_all_pm_reviews(monkeypatch, plan_decision):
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
            db.add(TeamMember(project_id=project_id, name="Planner", capacity_hours_per_week=40))
            db.commit()
        return "stories_drafted:1;tasks_drafted:1"

    def fake_scheduling(ctx, params, *, enqueue_agent4_review=True):
        _inputs, snapshot = build_draft_snapshot(project_id, start=date(2026, 11, 15))
        with SessionLocal() as db:
            create_draft_version(db, project_id=project_id, snapshot=snapshot, created_by="orchestrator",
                                 origin_key=params["origin_key"])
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

    def assert_restarted_at_gate(expected_kind: str):
        params = {**(_job_row(job_id).params or {}), "project_id": project_id}
        with postgres_checkpointer() as saver:
            first_graph = OrchestratorRunner(
                saver, JobContext(job_id, utcnow() + timedelta(seconds=60)), params, thread_id=thread_id
            )
            first_status = first_graph.status(project_id)
            restarted = OrchestratorRunner(
                saver, JobContext(job_id, utcnow() + timedelta(seconds=60)), params, thread_id=thread_id
            ).status(project_id)
        assert first_status["state"] == "waiting_for_pm"
        assert restarted["state"] == "waiting_for_pm"
        assert restarted["interrupt"]["kind"] == expected_kind
        assert restarted["run_id"] == run_id

    assert process_one()
    job = _job_row(job_id)
    assert job.status == "waiting_for_pm" and job.current_stage == "scope_gate"
    assert_restarted_at_gate("scope_approval")
    pm = pm_headers()
    assign_tl(project_id)
    assert client.post(f"/projects/{project_id}/scope/approve", json={}, headers=tl_headers()).status_code == 403
    req = client.get(f"/projects/{project_id}/requirements", headers=pm).json()[0]
    assert client.post(f"/projects/{project_id}/requirements/{req['id']}/decision",
                       json={"decision": "approved"}, headers=pm).status_code == 200
    scope = client.post(f"/projects/{project_id}/scope/approve", json={}, headers=pm)
    assert scope.status_code == 200, scope.text
    assert _job_row(job_id).status == "queued"
    repeated_scope = client.post(f"/projects/{project_id}/scope/approve", json={}, headers=pm)
    assert repeated_scope.status_code == 409

    assert process_one()
    job = _job_row(job_id)
    assert job.status == "waiting_for_pm" and job.current_stage == "planning_review"
    assert_restarted_at_gate("planning_review")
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
    assert_restarted_at_gate("plan_approval")
    with SessionLocal() as db:
        pv = db.scalar(select(PlanVersion).where(PlanVersion.project_id == project_id))
        version_id = pv.id
        version = pv.version
    if plan_decision == "approved":
        response = client.post(f"/projects/{project_id}/plan/versions/{version}/approve", json={}, headers=pm)
    else:
        response = client.post(f"/projects/{project_id}/plan/versions/{version}/reject",
                               json={"comment": "not ready"}, headers=pm)
    assert response.status_code == 200, response.text
    assert _job_row(job_id).status == "queued"

    assert process_one()
    job = _job_row(job_id)
    expected_status = "approved" if plan_decision == "approved" else "rejected"
    expected_result = "approved" if plan_decision == "approved" else "plan_rejected"
    assert job.status == "done" and job.result_ref == expected_result
    assert job.resume_payload is None
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        assert project.status == ("active" if plan_decision == "approved" else "planning")
        assert db.scalar(select(PlanVersion.status).where(PlanVersion.project_id == project_id)) == expected_status
        if plan_decision == "approved":
            assert db.scalar(select(PlanVersion.id).where(
                PlanVersion.project_id == project_id, PlanVersion.status == "approved"
            )) == version_id
        assert db.scalar(select(StaleMarker.id).where(StaleMarker.project_id == project_id)) is None

    # The old graph is no longer waiting, so repeated gate submission cannot resume it.
    repeated_after_completion = client.post(f"/projects/{project_id}/scope/approve", json={}, headers=pm)
    assert repeated_after_completion.status_code == 409

    # A fresh graph instance sees the same completed persisted thread and only execution identifiers.
    params = {**(_job_row(job_id).params or {}), "project_id": project_id}
    with postgres_checkpointer() as saver:
        runner = OrchestratorRunner(saver, JobContext(job_id, utcnow() + timedelta(seconds=60)), params,
                                    thread_id=thread_id)
        state = runner._graph.get_state(runner._config(project_id)).values
        assert set(state).issubset(OrchestratorState.__annotations__)
        assert not {"requirements", "tasks", "risks", "input_text"}.intersection(state)


def test_mid_graph_agent_failure_retries_without_duplicate_agent2_rows(monkeypatch):
    from types import SimpleNamespace

    pm = pm_headers()
    project_id = make_project(pm)["id"]
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        project.status = "planning"
        requirement = Requirement(
            project_id=project_id, type="functional", text="Online booking", status="approved",
            quote_verified=True, confidence=0.9, created_by_agent="agent1_extract",
        )
        db.add(requirement)
        db.flush()
        req_id = requirement.id
        job = Job(
            project_id=project_id,
            type="orchestrator.run",
            params={"run_id": uuid4().hex, "mode": "initial", "start_stage": "planning",
                    "_thread_id": f"orchestrator-retry:{uuid4().hex}"},
        )
        db.add(job)
        db.commit()
        job_id, thread_id = job.id, job.params["_thread_id"]

    parsed = PlanningOutput(
        stories=[{"ref": "S1", "requirement_id": req_id, "text": "Patients can book online",
                  "acceptance_criteria": ["Booking is confirmed"], "confidence": 0.9, "order": 1}],
        tasks=[{"ref": "T1", "story_ref": "S1", "title": "Build booking", "estimate_hours": 8,
                "depends_on": [], "confidence": 0.9, "order": 1, "is_critical": True,
                "rationale": "Enables online booking."}],
    )
    monkeypatch.setattr(
        agent2_plan, "generate_plan",
        lambda **kwargs: SimpleNamespace(parsed=parsed, run_id=None, soft_issues=[]),
    )
    monkeypatch.setattr(settings, "job_backoff_seconds", 0)
    real_stage = run_agent2_plan_stage
    calls = 0

    def fail_once_after_persist(ctx, params):
        nonlocal calls
        result = real_stage(ctx, params)
        calls += 1
        if calls == 1:
            raise RuntimeError("injected failure after Agent 2 persistence")
        return result

    monkeypatch.setattr(unified_graph, "run_agent2_plan_stage", fail_once_after_persist)
    assert process_one()
    failed = _job_row(job_id)
    assert failed.status == "queued" and failed.current_stage == "planning" and failed.stage_attempts == 1
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(UserStory).where(
            UserStory.project_id == project_id
        )) == 1
        assert db.scalar(select(func.count()).select_from(Task).where(Task.project_id == project_id)) == 1

    assert process_one()
    retried = _job_row(job_id)
    assert retried.status == "waiting_for_pm" and retried.current_stage == "planning_review"
    assert calls == 2
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(UserStory).where(
            UserStory.project_id == project_id
        )) == 1
        assert db.scalar(select(func.count()).select_from(Task).where(Task.project_id == project_id)) == 1

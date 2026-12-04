"""Tests for project decision memory, structured options, and decision application API."""
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db.models import Decision, PlanVersion, Task
from app.db.session import SessionLocal
from app.main import app
from helpers import make_project
from plan_helpers import build_draft_snapshot, seed_plan_data

client = TestClient(app)

PM = ("pm@nexus.test", "pm12345")
TL = ("leader@nexus.test", "leader12345")


def login(email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


@pytest.fixture
def pm():
    return login(*PM)


@pytest.fixture
def tl():
    return login(*TL)


@pytest.fixture
def project_id(pm):
    res = client.post(
        "/projects",
        json={
            "name": "Decision Test Project",
            "goal": "Test decision APIs",
            "start_date": "2026-11-01",
            "end_date": "2026-12-01",
            "brief": "Project brief for decision memory testing.",
        },
        headers=pm,
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_decisions_rbac_and_auth(project_id, pm, tl):
    # Unauthenticated -> 401
    assert client.post(f"/projects/{project_id}/decisions/options", json={"summary": "test"}).status_code == 401
    assert client.get(f"/projects/{project_id}/decisions").status_code == 401
    assert client.post(f"/projects/{project_id}/decisions", json={"title": "t", "rationale": "r", "chosen_option_key": "k"}).status_code == 401
    assert client.post(f"/projects/{project_id}/decisions/1/apply").status_code == 401

    # Team Leader -> 403
    assert client.post(f"/projects/{project_id}/decisions/options", json={"summary": "test"}, headers=tl).status_code == 403
    assert client.get(f"/projects/{project_id}/decisions", headers=tl).status_code == 403
    assert client.post(f"/projects/{project_id}/decisions", json={"title": "t", "rationale": "r", "chosen_option_key": "k"}, headers=tl).status_code == 403
    assert client.post(f"/projects/{project_id}/decisions/1/apply", headers=tl).status_code == 403

    # PM -> 200/201 success
    res_opts = client.post(f"/projects/{project_id}/decisions/options", json={"summary": "test"}, headers=pm)
    assert res_opts.status_code == 200


def test_post_decision_options(project_id, pm):
    res = client.post(
        f"/projects/{project_id}/decisions/options",
        json={
            "context_type": "schedule_variance",
            "summary": "Task delayed by 5 days.",
        },
        headers=pm,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert "options" in data
    assert "past_memory" in data

    options = data["options"]
    assert len(options) >= 3
    option_keys = {opt["key"] for opt in options}
    expected_keys = {"absorb_delay", "reassign_load", "defer_to_milestone", "fast_track"}
    assert expected_keys.issubset(option_keys) or len(option_keys.intersection(expected_keys)) >= 3


def test_supervisor_recommendations_keep_rule_evidence_and_record_pm_disposition(
    project_id, pm, tl, monkeypatch,
):
    from app.supervisor import recommend as supervisor
    from sqlalchemy import func, select

    facts = [{"id": project_id, "name": "P", "status": "active", "end_date": "2026-12-01",
              "risks": [], "blockers": [], "members": [], "milestones": [], "tasks": []}]
    monkeypatch.setattr(supervisor, "project_facts", lambda db, user, today=None: facts)
    def fake_llm(**kwargs):
        return SimpleNamespace(parsed=SimpleNamespace(recommendations=[SimpleNamespace(
            reason="Late", impact="Delivery slips", rule="invented", project_id=-1,
        )]))
    monkeypatch.setattr(supervisor, "run_structured", fake_llm)

    assert client.get("/supervisor/recommendations").status_code == 401
    assert client.get("/supervisor/recommendations", headers=tl).status_code == 403
    response = client.get("/supervisor/recommendations", headers=pm)
    assert response.status_code == 200, response.text
    recommendations = response.json()["recommendations"]
    assert recommendations and all({"reason", "impact", "evidence"} <= set(r) for r in recommendations)
    item = recommendations[0]
    assert item["rule"] == "project_delayed"
    assert item["evidence"]["project_id"] == project_id
    assert item["reason"] == "Late" and item["impact"] == "Delivery slips"
    assert item["project_id"] == project_id  # model wording cannot overwrite rule facts
    assert item["evidence"]["rule"] == "project_delayed"

    # Generation is read-only and repeatable; it must not create decision duplicates.
    repeated = client.get("/supervisor/recommendations", headers=pm)
    assert repeated.status_code == 200
    assert repeated.json()["recommendations"] == response.json()["recommendations"]
    with SessionLocal() as db:
        decisions_before = db.scalar(select(func.count()).select_from(Decision).where(Decision.project_id == project_id))
        tasks_before = [
            {column.name: getattr(row, column.name) for column in Task.__table__.columns}
            for row in db.scalars(select(Task).where(Task.project_id == project_id).order_by(Task.id))
        ]
        plans_before = [
            {column.name: getattr(row, column.name) for column in PlanVersion.__table__.columns}
            for row in db.scalars(select(PlanVersion).where(PlanVersion.project_id == project_id).order_by(PlanVersion.id))
        ]

    for disposition in ("approve", "reject", "modify", "request_info", "defer"):
        payload = {"recommendation": item, "decision": disposition, "note": "PM review"}
        saved = client.post(f"/supervisor/projects/{project_id}/recommendations/decision",
                            json=payload, headers=pm)
        assert saved.status_code == 201, saved.text
        assert saved.json()["decision"] == disposition
        assert saved.json()["status"] == "recorded"
        assert saved.json()["evidence"] == item["evidence"]
    assert client.post(f"/supervisor/projects/{project_id}/recommendations/decision",
                       json={"recommendation": item, "decision": "defer"}, headers=tl).status_code == 403
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Decision).where(Decision.project_id == project_id)) == decisions_before + 5
        assert [
            {column.name: getattr(row, column.name) for column in Task.__table__.columns}
            for row in db.scalars(select(Task).where(Task.project_id == project_id).order_by(Task.id))
        ] == tasks_before
        assert [
            {column.name: getattr(row, column.name) for column in PlanVersion.__table__.columns}
            for row in db.scalars(select(PlanVersion).where(PlanVersion.project_id == project_id).order_by(PlanVersion.id))
        ] == plans_before


def test_record_and_list_decisions(project_id, pm):
    # Record PM decision
    payload = {
        "title": "Absorb Delay Strategy",
        "rationale": "Team has capacity to absorb 3 days of delay.",
        "chosen_option_key": "absorb_delay",
        "options": [
            {
                "key": "absorb_delay",
                "title": "Absorb Delay",
                "impact_summary": "No schedule change",
                "recommended_trigger_type": "schedule_variance",
            }
        ],
        "constraints": {"lock_task_ids": [1]},
    }
    res_post = client.post(f"/projects/{project_id}/decisions", json=payload, headers=pm)
    assert res_post.status_code == 201, res_post.text
    created = res_post.json()
    assert created["title"] == payload["title"]
    assert created["chosen_option_key"] == "absorb_delay"
    assert created["status"] == "recorded"
    decision_id = created["id"]

    # List decisions
    res_get = client.get(f"/projects/{project_id}/decisions", headers=pm)
    assert res_get.status_code == 200, res_get.text
    decisions_list = res_get.json()
    assert isinstance(decisions_list, list)
    assert any(d["id"] == decision_id for d in decisions_list)


def test_apply_decision(project_id, pm):
    # First record a decision
    payload = {
        "title": "Reassign Load Strategy",
        "rationale": "Reassign tasks to balance team workload.",
        "chosen_option_key": "reassign_load",
        "constraints": {"lock_task_ids": [10]},
    }
    res_post = client.post(f"/projects/{project_id}/decisions", json=payload, headers=pm)
    assert res_post.status_code == 201, res_post.text
    decision_id = res_post.json()["id"]

    # Apply decision
    res_apply = client.post(
        f"/projects/{project_id}/decisions/{decision_id}/apply",
        json={"input_revision": "rev-1"},
        headers=pm,
    )
    assert res_apply.status_code == 201, res_apply.text
    rebuild_result = res_apply.json()
    # Verify rebuild result structure or success indication
    assert rebuild_result is not None


def _published_project(pm):
    pid = make_project(pm)["id"]
    data = seed_plan_data(pid)
    _inputs, snapshot = build_draft_snapshot(pid)
    with SessionLocal() as s:
        s.add(
            PlanVersion(
                project_id=pid,
                version=1,
                status="approved",
                snapshot=snapshot,
                created_by="test",
                diff_from_prev={"initial": True, "summary": {"changes": 0}, "changes": []},
            )
        )
        for row in snapshot["tasks"]:
            task = s.get(Task, row["id"])
            task.start = date.fromisoformat(row["start"])
            task.end = date.fromisoformat(row["end"])
            task.assignee_member_id = row.get("assignee_member_id")
        s.commit()
    return pid, data


def test_options_are_computed_from_project_data(pm):
    pid, data = _published_project(pm)
    with SessionLocal() as s:
        s.get(Task, data["task_ids"][0]).status = "blocked"
        s.commit()

    res = client.post(
        f"/projects/{pid}/decisions/options",
        json={"context_type": "blocker", "summary": "First task is blocked"},
        headers=pm,
    )
    assert res.status_code == 200, res.text
    options = {opt["key"]: opt for opt in res.json()["options"]}
    assert set(options) == {"absorb_delay", "reassign_load", "defer_to_milestone", "fast_track"}

    for opt in options.values():
        assert isinstance(opt["feasible"], bool)
        assert isinstance(opt["affected_task_ids"], list)

    # The blocked task drives the computed impact, not a fixed template.
    assert data["task_ids"][0] in options["absorb_delay"]["affected_task_ids"]
    assert "working day" in options["absorb_delay"]["impact_summary"]
    # No milestone exists: deferral is correctly reported as unavailable.
    assert options["defer_to_milestone"]["feasible"] is False
    assert options["defer_to_milestone"]["constraints"] == {}
    # Fast-track ships the exact task list its rebuild will compress.
    if options["fast_track"]["feasible"]:
        assert options["fast_track"]["constraints"]["fast_track_task_ids"]
        assert options["fast_track"]["constraints"]["compress_days"] == 1


def test_apply_reassign_decision_moves_task_and_stages_draft(pm):
    pid, data = _published_project(pm)
    task_id = data["task_ids"][0]
    member_id = data["member_ids"][1]

    res = client.post(
        f"/projects/{pid}/decisions",
        json={
            "title": "Rebalance the first task",
            "rationale": "Second member has spare capacity.",
            "chosen_option_key": "reassign_load",
            "constraints": {"reassign": {str(task_id): member_id}},
        },
        headers=pm,
    )
    assert res.status_code == 201, res.text
    decision_id = res.json()["id"]

    res_apply = client.post(
        f"/projects/{pid}/decisions/{decision_id}/apply",
        json={"input_revision": "rev-reassign-1"},
        headers=pm,
    )
    assert res_apply.status_code == 201, res_apply.text
    assert res_apply.json()["summary_json"]["reassigned_task_ids"] == [task_id]
    assert res_apply.json()["summary_json"]["draft_version"] == 2

    with SessionLocal() as s:
        assert s.get(Task, task_id).assignee_member_id == member_id
        assert s.get(Decision, decision_id).status == "applied"
        draft = s.query(PlanVersion).filter_by(project_id=pid, version=2).one()
        assert {row["id"]: row for row in draft.snapshot["tasks"]}[task_id][
            "assignee_member_id"
        ] == member_id

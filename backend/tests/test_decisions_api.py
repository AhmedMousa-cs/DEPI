"""Tests for project decision memory, structured options, and decision application API."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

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
    assert res_apply.status_code == 200, res_apply.text
    rebuild_result = res_apply.json()
    # Verify rebuild result structure or success indication
    assert rebuild_result is not None

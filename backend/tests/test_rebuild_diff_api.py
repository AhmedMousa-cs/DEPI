"""Tests for Post-Rebuild Diff & Simulation Summary API (PR 3B)."""
from __future__ import annotations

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
            "name": "Rebuild Diff Test Project",
            "goal": "Test rebuild diff summary API",
            "start_date": "2026-11-01",
            "end_date": "2026-12-01",
            "brief": "Project brief for rebuild diff testing.",
        },
        headers=pm,
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_rebuild_diff_404_and_rbac(project_id, pm, tl):
    # 404 when no rebuild run exists (PM user)
    res_latest = client.get(f"/projects/{project_id}/rebuild/latest-diff", headers=pm)
    assert res_latest.status_code == 404, res_latest.text

    res_run = client.get(f"/projects/{project_id}/rebuild/runs/99999/diff", headers=pm)
    assert res_run.status_code == 404, res_run.text

    # Team Leader RBAC (403)
    res_tl_latest = client.get(f"/projects/{project_id}/rebuild/latest-diff", headers=tl)
    assert res_tl_latest.status_code == 403, res_tl_latest.text

    res_tl_run = client.get(f"/projects/{project_id}/rebuild/runs/1/diff", headers=tl)
    assert res_tl_run.status_code == 403, res_tl_run.text


def test_rebuild_diff_accurate_counts_after_rebuild(project_id, pm):
    # Trigger a rebuild first
    rebuild_payload = {
        "trigger_type": "schedule",
        "input_revision": "rev-diff-1",
        "risk_only": False,
    }
    res_rebuild = client.post(f"/projects/{project_id}/rebuild", json=rebuild_payload, headers=pm)
    assert res_rebuild.status_code == 201, res_rebuild.text
    rebuild_data = res_rebuild.json()
    run_id = rebuild_data["id"]

    # Test GET /projects/{project_id}/rebuild/latest-diff (200)
    res_latest = client.get(f"/projects/{project_id}/rebuild/latest-diff", headers=pm)
    assert res_latest.status_code == 200, res_latest.text
    diff_summary = res_latest.json()

    assert diff_summary["run_id"] == run_id
    assert diff_summary["trigger_type"] == "schedule"
    assert diff_summary["status"] == "completed"
    assert "preserved_task_count" in diff_summary
    assert "regenerated_task_count" in diff_summary
    assert "diff_summary" in diff_summary
    assert "before_snapshot" in diff_summary
    assert "after_snapshot" in diff_summary
    assert "impacted_milestones" in diff_summary

    # Test GET /projects/{project_id}/rebuild/runs/{run_id}/diff (200)
    res_run = client.get(f"/projects/{project_id}/rebuild/runs/{run_id}/diff", headers=pm)
    assert res_run.status_code == 200, res_run.text
    run_diff = res_run.json()
    assert run_diff["run_id"] == run_id
    assert run_diff["preserved_task_count"] == diff_summary["preserved_task_count"]
    assert run_diff["regenerated_task_count"] == diff_summary["regenerated_task_count"]

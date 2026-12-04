"""Source and execution-event inputs enqueue invalidations, never rebuild jobs."""
from datetime import date

import pytest
from sqlalchemy import select

from app.api import events as events_api
from app.db.models import ExecutionEvent, PlanVersion, Project, StaleMarker
from app.db.session import SessionLocal
from helpers import client, make_project, pm_headers
from plan_helpers import build_draft_snapshot, seed_plan_data


def _active_project():
    pm = pm_headers()
    project_id = make_project(pm)["id"]
    seed_plan_data(project_id)
    _inputs, snapshot = build_draft_snapshot(project_id, start=date(2026, 11, 16))
    with SessionLocal() as db:
        db.get(Project, project_id).status = "active"
        db.add(PlanVersion(project_id=project_id, version=1, status="approved", snapshot=snapshot,
                           diff_from_prev={"initial": True}, created_by="test"))
        db.commit()
    return project_id


def test_active_execution_source_records_extraction_marker():
    project_id = _active_project()
    response = client.post(
        f"/projects/{project_id}/sources",
        data={"kind": "note", "text": "A newly discovered scope requirement"},
        headers=pm_headers(),
    )
    assert response.status_code == 201, response.text
    with SessionLocal() as db:
        marker = db.scalar(select(StaleMarker).where(StaleMarker.project_id == project_id))
        assert marker is not None and marker.stage == "extraction"
        assert f"Execution source {response.json()['id']}" in marker.reason


@pytest.mark.parametrize(
    ("category", "event_type", "severity", "expected_stage"),
    [
        ("scope_addition", "progress", "medium", "extraction"),
        ("blocker", "blocker_note", "high", "scheduling"),
        ("general", "general", "critical", "risk"),
    ],
)
def test_active_execution_event_records_stage_marker(monkeypatch, category, event_type, severity, expected_stage):
    project_id = _active_project()

    def fake_interpret(db, *, project_id, raw_text, user):
        event = ExecutionEvent(
            project_id=project_id, raw_text=raw_text, summary=raw_text, category=category,
            event_type=event_type, severity=severity, confidence=0.9, evidence=[raw_text],
            created_by=user.email,
        )
        db.add(event)
        db.flush()
        return event

    monkeypatch.setattr(events_api, "interpret_execution_event", fake_interpret)
    response = client.post(f"/projects/{project_id}/events", json={"raw_text": "A new project update"},
                           headers=pm_headers())
    assert response.status_code == 201, response.text
    with SessionLocal() as db:
        marker = db.scalar(select(StaleMarker).where(StaleMarker.project_id == project_id))
        assert marker is not None and marker.stage == expected_stage

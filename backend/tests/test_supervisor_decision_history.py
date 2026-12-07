"""Supervisor decision history: PM dispositions with linked change/plan outcome."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.supervisor import decision_outcome
from app.db.models import ChangeRequest, Decision, PlanVersion, User
from app.db.session import SessionLocal
from app.main import app
from app.services.decisions import record_pm_decision
from app.supervisor.recommend import record_recommendation_decision
from helpers import make_project, pm_headers, tl_headers

client = TestClient(app)


@pytest.mark.parametrize("disposition,change_status,plan_status,expected", [
    ("approve", None, None, ("recorded", "Recorded - no plan change")),
    ("approve", "draft", None, ("change_in_review", "Change draft awaiting review")),
    ("approve", "approved", "draft", ("plan_review_pending", "Change accepted - plan review pending")),
    ("approve", "approved", "approved", ("published", "Change published to the plan")),
    ("approve", "rejected", None, ("change_rejected", "Change rejected")),
    ("reject", None, None, ("rejected", "Rejected - no plan change")),
    ("defer", None, None, ("deferred", "Deferred for later review")),
    ("request_info", None, None, ("info_requested", "Waiting for more information")),
    ("modify", None, None, ("modify_noted", "Modification noted for the team")),
])
def test_decision_outcome_mapping(disposition, change_status, plan_status, expected):
    assert decision_outcome(disposition, change_status, plan_status) == expected


def _pm_id():
    with SessionLocal() as s:
        return s.scalar(select(User.id).where(User.email == "pm@nexus.test"))


def _recommendation(project_id):
    return {
        "rule": "project_delayed",
        "reason": "The project is past its planned end date.",
        "impact": "Delivery slips unless the PM resequences the work.",
        "evidence": {
            "rule": "project_delayed",
            "project_id": project_id,
            "project_name": "History project",
            "subject": "Planned end date",
            "severity": "high",
            "days_overdue": 4,
        },
    }


def test_supervisor_decision_history_lists_dispositions_and_linked_outcome():
    pm = pm_headers()
    project = make_project(pm, name="History project")
    project_id = project["id"]
    recommendation = _recommendation(project_id)

    with SessionLocal() as s:
        approve = record_recommendation_decision(
            s, project_id=project_id, recommendation=recommendation,
            decision="approve", note="Accept and fix the dates", created_by=_pm_id(),
        )
        reject = record_recommendation_decision(
            s, project_id=project_id, recommendation=recommendation,
            decision="reject", note="No change this month", created_by=_pm_id(),
        )
        manual = record_pm_decision(
            s, project_id, "manual project decision", "not a supervisor alert", "approve",
            constraints={"disposition": "approve"}, created_by=_pm_id(),
        )
        approve_id, reject_id, manual_id = approve.id, reject.id, manual.id

    assert client.get("/supervisor/decisions").status_code == 401
    assert client.get("/supervisor/decisions", headers=tl_headers()).status_code == 403
    response = client.get("/supervisor/decisions", headers=pm)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["generated_at"]
    rows = {row["id"]: row for row in payload["decisions"]}
    assert approve_id in rows and reject_id in rows
    assert manual_id not in rows  # only supervisor dispositions belong in this log

    approved = rows[approve_id]
    assert approved["project_name"] == "History project"
    assert approved["rule"] == "project_delayed"
    assert approved["subject"] == "Planned end date"
    assert approved["severity"] == "high"
    assert approved["disposition"] == "approve"
    assert approved["disposition_label"] == "Approved"
    assert approved["note"] == "Accept and fix the dates"
    assert approved["decided_by_name"] == "Demo PM"
    assert approved["outcome_key"] == "recorded"
    assert approved["source_change_id"] is None

    assert rows[reject_id]["disposition_label"] == "Rejected"
    assert rows[reject_id]["outcome_key"] == "rejected"

    # Link the approved disposition to a draft change, then move it through review.
    with SessionLocal() as s:
        change = ChangeRequest(project_id=project_id, kind="supervisor_task_update",
                               payload={"before": {}, "after": {}}, impact={},
                               reason="Apply the approved dates", created_by="pm@nexus.test",
                               status="draft")
        s.add(change)
        s.commit()
        s.refresh(change)
        s.get(Decision, approve_id).source_change_id = change.id
        s.commit()
        change_id = change.id

    reviewed = {row["id"]: row for row in client.get("/supervisor/decisions", headers=pm).json()["decisions"]}
    assert reviewed[approve_id]["source_change_id"] == change_id
    assert reviewed[approve_id]["change_status"] == "draft"
    assert reviewed[approve_id]["outcome_key"] == "change_in_review"

    with SessionLocal() as s:
        version = PlanVersion(project_id=project_id, version=1, status="draft",
                              snapshot={"tasks": []}, created_by="pm@nexus.test")
        s.add(version)
        s.flush()
        change = s.get(ChangeRequest, change_id)
        change.status = "approved"
        change.plan_version_id = version.id
        s.commit()
        version_id = version.id

    pending = {row["id"]: row for row in client.get("/supervisor/decisions", headers=pm).json()["decisions"]}
    assert pending[approve_id]["plan_version_id"] == version_id
    assert pending[approve_id]["plan_version_status"] == "draft"
    assert pending[approve_id]["outcome_key"] == "plan_review_pending"

    with SessionLocal() as s:
        s.get(PlanVersion, version_id).status = "approved"
        s.commit()

    published = {row["id"]: row for row in client.get("/supervisor/decisions", headers=pm).json()["decisions"]}
    assert published[approve_id]["outcome_key"] == "published"
    assert published[approve_id]["outcome_label"] == "Change published to the plan"


def test_supervisor_recommendations_include_generated_at(monkeypatch):
    from app.supervisor import recommend as supervisor

    pm = pm_headers()
    project_id = make_project(pm, name="Freshness project")["id"]
    facts = [{"id": project_id, "name": "Freshness project", "status": "active",
              "end_date": "2000-01-01", "risks": [], "blockers": [], "members": [],
              "milestones": [], "tasks": []}]
    monkeypatch.setattr(supervisor, "project_facts", lambda db, user, today=None: facts)
    monkeypatch.setattr(supervisor, "run_structured", lambda **kwargs: SimpleNamespace(
        parsed=supervisor._WordingList(recommendations=[{"reason": "Late", "impact": "Slips"}])
    ))
    response = client.get("/supervisor/recommendations", headers=pm)
    assert response.status_code == 200, response.text
    assert response.json()["generated_at"]
    assert response.json()["recommendations"][0]["rule"] == "project_delayed"

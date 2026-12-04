"""The scope API must never fall back to the legacy gate for orchestrator-owned projects."""
import pytest

from app.db.models import Job, Requirement
from app.db.session import SessionLocal
from app.orchestrator.checkpoints import postgres_checkpointer
from helpers import client, make_project, pm_headers


@pytest.fixture(autouse=True)
def _clean_legacy_scope_threads():
    """Project ids restart after each test, so legacy threads must not leak between tests."""

    def wipe():
        with postgres_checkpointer() as saver:
            delete = getattr(saver, "delete_thread", None)
            if delete:
                for i in range(1, 21):
                    delete(f"project:{i}:scope")

    wipe()
    yield
    wipe()


def _mark_orchestrator_owned(project_id: int, status: str = "done"):
    with SessionLocal() as s:
        s.add(Job(project_id=project_id, type="orchestrator.run", status=status,
                  params={"run_id": "test-run"}))
        s.commit()


def _seed_approved_requirement(project_id: int):
    with SessionLocal() as s:
        s.add(Requirement(
            project_id=project_id, type="functional", text="Online booking",
            status="approved", quote_verified=True, confidence=0.9,
            created_by_agent="agent1_extract",
        ))
        s.commit()


def test_orchestrator_owned_project_never_falls_back_to_legacy_gate():
    pm = pm_headers()
    pid = make_project(pm)["id"]
    _mark_orchestrator_owned(pid)  # the project was started by the orchestrator
    _seed_approved_requirement(pid)  # pass the pre-checks so approve reaches the gate

    status = client.get(f"/projects/{pid}/scope/status", headers=pm)
    assert status.status_code == 200
    assert status.json()["gate"] == "not_started"  # no misleading legacy state

    r = client.post(f"/projects/{pid}/scope/approve", json={}, headers=pm)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "orchestrator_not_at_scope_gate"


def test_non_orchestrator_project_still_uses_legacy_gate_normally():
    pm = pm_headers()
    pid = make_project(pm)["id"]
    # No orchestrator.run job exists for this project, so the legacy path is untouched.
    assert client.post(f"/projects/{pid}/scope/open", headers=pm).status_code == 409

    with SessionLocal() as s:
        s.add(Requirement(
            project_id=pid, type="functional", text="Online booking", status="draft",
            quote_verified=True, confidence=0.9, created_by_agent="agent1_extract",
        ))
        s.commit()

    opened = client.post(f"/projects/{pid}/scope/open", headers=pm)
    assert opened.status_code == 200, opened.text
    assert opened.json()["gate"] == "waiting_for_pm"

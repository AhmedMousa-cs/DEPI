from app.db.models import Job, Source
from app.db.session import SessionLocal
from helpers import client, make_project, pm_headers


def test_orchestrator_start_status_retry_cancel_and_manual_job_exclusion():
    pm = pm_headers()
    project_id = make_project(pm)["id"]
    with SessionLocal() as db:
        db.add(Source(project_id=project_id, kind="transcript", title="brief",
                      content_text="Patients need online booking.", phase="initial"))
        db.commit()

    started = client.post(f"/projects/{project_id}/orchestrator/start", headers=pm)
    assert started.status_code == 202, started.text
    job_id = started.json()["id"]
    assert started.json()["type"] == "orchestrator.run"
    assert client.get(f"/projects/{project_id}/orchestrator", headers=pm).status_code == 200
    manual = client.post(f"/projects/{project_id}/jobs", json={"type": "agent1.extract"}, headers=pm)
    assert manual.status_code == 409 and manual.json()["detail"]["code"] == "orchestrator_active"

    with SessionLocal() as db:
        job = db.get(Job, job_id)
        job.status = "failed"
        job.error = "test failure"
        job.stage_attempts = 3
        db.commit()
    retried = client.post(f"/projects/{project_id}/orchestrator/retry", headers=pm)
    assert retried.status_code == 202, retried.text
    assert retried.json()["status"] == "queued"
    with SessionLocal() as db:
        assert db.get(Job, job_id).stage_attempts == 0

    cancelled = client.post(f"/projects/{project_id}/orchestrator/cancel", headers=pm)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"

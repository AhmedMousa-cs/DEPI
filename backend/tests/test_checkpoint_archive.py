import pytest

import app.services.job_handlers  # noqa: F401
from app.db.models import Job, Requirement, Source
from app.db.session import SessionLocal
from app.orchestrator.checkpoint_archive import ARCHIVE_SUFFIX, archive_spike_checkpoints
from app.orchestrator.checkpoints import postgres_checkpointer
from app.orchestrator.graph import AuditBusinessWriter, GraphRunner
from app.orchestrator import unified_graph
from app.services.jobs import process_one
from helpers import client, make_project, pm_headers


def _thread_counts(thread_id: str) -> dict[str, int]:
    with postgres_checkpointer() as saver:
        return {
            table: saver.conn.execute(
                f"SELECT count(*) AS n FROM {table} WHERE thread_id = %s",
                (thread_id,),
            ).fetchone()["n"]
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
        }


def test_spike_thread_is_archived_idempotently_before_unified_run(monkeypatch):
    pm = pm_headers()
    project_id = make_project(pm)["id"]
    with SessionLocal() as db:
        db.add(Source(project_id=project_id, kind="transcript", title="brief",
                      content_text="Patients need online booking.", phase="initial"))
        db.commit()

    source = f"project:{project_id}"
    archive = f"{source}{ARCHIVE_SUFFIX}"
    try:
        with postgres_checkpointer() as saver:
            spike_state = GraphRunner(saver, AuditBusinessWriter()).start(project_id, "legacy spike")
            assert spike_state["state"] == "waiting_for_pm"
        original_counts = _thread_counts(source)
        assert original_counts["checkpoints"] > 0

        with SessionLocal() as db:
            queued = Job(project_id=project_id, type="orchestrator.run", params={"run_id": "archive-lock-test"})
            db.add(queued)
            db.commit()
            queued_id = queued.id
        with pytest.raises(RuntimeError, match="active orchestrator job"):
            archive_spike_checkpoints(project_ids={project_id})
        assert _thread_counts(source) == original_counts

        with SessionLocal() as db:
            db.delete(db.get(Job, queued_id))
            db.commit()
        moved = archive_spike_checkpoints(project_ids={project_id})
        assert len(moved) == 1 and moved[0]["source"] == source and moved[0]["archive"] == archive
        assert moved[0]["rows"] == original_counts
        assert _thread_counts(source) == {table: 0 for table in original_counts}
        assert _thread_counts(archive) == original_counts
        assert archive_spike_checkpoints(project_ids={project_id}) == []

        def fake_extraction(ctx, params, **kwargs):
            with SessionLocal() as db:
                db.add(Requirement(
                    project_id=project_id, type="functional", text="Online booking", status="draft",
                    quote_verified=True, confidence=0.9, created_by_agent="agent1_extract",
                ))
                db.commit()
            return "requirements_drafted:1"

        monkeypatch.setattr(unified_graph, "run_agent1_extract_stage", fake_extraction)
        started = client.post(f"/projects/{project_id}/orchestrator/start", headers=pm)
        assert started.status_code == 202, started.text
        assert process_one()
        with SessionLocal() as db:
            job = db.get(Job, started.json()["id"])
            assert job.status == "waiting_for_pm" and job.current_stage == "scope_gate"
        assert _thread_counts(source)["checkpoints"] > 0
        assert _thread_counts(archive) == original_counts
    finally:
        with postgres_checkpointer() as saver:
            saver.delete_thread(source)
            saver.delete_thread(archive)


def test_checkpoint_archiver_refuses_non_test_database_before_connecting():
    with pytest.raises(RuntimeError, match="nexus_test"):
        archive_spike_checkpoints("postgresql://example/nexus")

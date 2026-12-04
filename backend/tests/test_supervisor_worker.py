from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import func, select, text

from app.db.models import Notification
from app.db.session import SessionLocal
from app.supervisor import recommend
from helpers import make_project, pm_headers


def test_periodic_supervisor_deduplicates_and_skips_overlapping_cycles(monkeypatch):
    project_id = make_project(pm_headers())["id"]
    facts = [{"id": project_id, "name": "P", "status": "active",
              "end_date": (date.today() - timedelta(days=1)).isoformat(), "risks": [],
              "blockers": [], "members": [], "milestones": [], "tasks": []}]
    monkeypatch.setattr(recommend, "project_facts", lambda db, user, today=None: facts)
    calls = []

    def fake_llm(**kwargs):
        calls.append(1)
        return SimpleNamespace(parsed=recommend._WordingList(recommendations=[
            {"reason": "Behind", "impact": "Target may slip"}
        ]))

    monkeypatch.setattr(recommend, "run_structured", fake_llm)
    assert recommend.run_supervisor_cycle() is True
    assert recommend.run_supervisor_cycle() is True
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Notification).where(
            Notification.project_id == project_id,
            Notification.kind == "supervisor_recommendation")) == 1

    lock_holder = SessionLocal()
    lock_holder.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": recommend.SUPERVISOR_LOCK_KEY})
    try:
        before = len(calls)
        assert recommend.run_supervisor_cycle() is False
        assert len(calls) == before
    finally:
        lock_holder.rollback()  # transaction-scoped lock is released with this rollback
        lock_holder.close()


def test_failed_supervisor_cycle_releases_lock_for_next_cycle(monkeypatch):
    project_id = make_project(pm_headers())["id"]
    monkeypatch.setattr(recommend, "project_facts", lambda db, user, today=None: [{
        "id": project_id, "name": "P", "status": "active",
        "end_date": (date.today() - timedelta(days=1)).isoformat(),
        "risks": [], "blockers": [], "members": [], "milestones": [], "tasks": [],
    }])
    attempts = []

    def fail_once(**kwargs):
        attempts.append(True)
        if len(attempts) == 1:
            raise RuntimeError("simulated supervisor failure")
        return SimpleNamespace(parsed=recommend._WordingList(recommendations=[
            {"reason": "Behind", "impact": "Target may slip"}
        ]))

    monkeypatch.setattr(recommend, "run_structured", fail_once)
    try:
        recommend.run_supervisor_cycle()
        assert False, "the first cycle should fail"
    except RuntimeError as exc:
        assert str(exc) == "simulated supervisor failure"
    assert recommend.run_supervisor_cycle() is True


def test_worker_invokes_supervisor_on_configured_interval(monkeypatch):
    from app import worker

    ticks = iter((61, 62, 63))
    invoked = []
    monkeypatch.setattr(worker, "_stop", False)
    monkeypatch.setattr(worker, "initialize_postgres_checkpoints", lambda: None)
    monkeypatch.setattr(worker.signal, "signal", lambda *args: None)
    monkeypatch.setattr(worker, "recover_stale", lambda: 0)
    monkeypatch.setattr(worker, "recover_resumable_jobs", lambda: 0)
    monkeypatch.setattr(worker, "process_one", lambda: False)
    monkeypatch.setattr(worker, "run_supervisor_cycle", lambda: invoked.append(True))
    monkeypatch.setattr(worker.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(worker.settings, "job_recovery_interval_seconds", 1000)
    monkeypatch.setattr(worker.settings, "supervisor_interval_minutes", 1)
    monkeypatch.setattr(worker.time, "sleep", lambda _seconds: setattr(worker, "_stop", True))
    worker.main()
    assert invoked == [True]

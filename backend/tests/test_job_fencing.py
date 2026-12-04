"""Fencing-token tests: a recovered job cannot be settled by its previous worker."""
from datetime import timedelta

import app.services.job_handlers  # noqa: F401  (registers demo.echo)
from app.db.models import Job
from app.db.session import SessionLocal
from app.services.jobs import claim_next_job, process_one, recover_stale, utcnow
from helpers import make_project, pm_headers


def new_project():
    return make_project(pm_headers())["id"]


def add_job(pid):
    with SessionLocal() as s:
        j = Job(project_id=pid, type="demo.echo", params={"steps": 1})
        s.add(j)
        s.commit()
        return j.id


def test_claim_assigns_a_fresh_lease_each_time():
    jid = add_job(new_project())
    with SessionLocal() as db:
        job = claim_next_job(db)
        first_lease = job.lease_id
        assert first_lease is not None

    # Simulate a dead worker and let recovery invalidate the lease.
    with SessionLocal() as s:
        j = s.get(Job, jid)
        j.heartbeat_at = utcnow() - timedelta(seconds=999)
        s.commit()
    assert recover_stale() == 1
    with SessionLocal() as s:
        j = s.get(Job, jid)
        assert j.lease_id is None and j.status == "queued"

    with SessionLocal() as db:
        job2 = claim_next_job(db)
        assert job2.lease_id is not None and job2.lease_id != first_lease


def test_stale_worker_cannot_overwrite_the_new_attempt_s_result():
    """The exact race: the old worker settles after a new worker already finished the job."""
    from app.services import jobs as jobs_mod

    jid = add_job(new_project())
    with SessionLocal() as db:
        job = claim_next_job(db)
    old_lease = job.lease_id  # the "old" worker holds this lease

    # The job goes stale, is requeued, and the lease is invalidated.
    with SessionLocal() as s:
        j = s.get(Job, jid)
        j.heartbeat_at = utcnow() - timedelta(seconds=999)
        s.commit()
    recover_stale()

    # A new worker claims it with a fresh lease and finishes it.
    assert process_one() is True
    with SessionLocal() as s:
        assert s.get(Job, jid).status == "done"

    # The old worker now tries to settle with its stale lease: must be a silent no-op.
    jobs_mod._settle_done(jid, "stale-result-should-be-ignored", lease_id=old_lease)
    with SessionLocal() as s:
        final = s.get(Job, jid)
        assert final.status == "done"
        assert final.result_ref != "stale-result-should-be-ignored"

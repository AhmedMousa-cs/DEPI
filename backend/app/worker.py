"""Run with: python -m app.worker"""
import logging
import signal
import time

import app.services.job_handlers  # noqa: F401  (registers handlers)
from app.config import settings
from app.orchestrator.checkpoints import initialize_postgres_checkpoints
from app.services.jobs import process_one, recover_resumable_jobs, recover_stale
from app.supervisor.recommend import run_supervisor_cycle

log = logging.getLogger("nexus.worker")
_stop = False


def _request_stop(signum, frame) -> None:
    global _stop
    _stop = True
    log.info("stop requested; finishing the current job first")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)
    initialize_postgres_checkpoints()
    log.info("worker started")
    last_recovery = 0.0
    last_supervisor = 0.0
    while not _stop:
        did_work = False
        try:
            if time.monotonic() - last_recovery >= settings.job_recovery_interval_seconds:
                n = recover_stale() + recover_resumable_jobs()
                last_recovery = time.monotonic()
                if n:
                    log.warning("recovered %d stale job(s)", n)
            if time.monotonic() - last_supervisor >= settings.supervisor_interval_minutes * 60:
                last_supervisor = time.monotonic()
                run_supervisor_cycle()
            did_work = process_one()
        except Exception:  # noqa: BLE001  (never let the loop die)
            log.exception("worker loop error")
        if not did_work:
            time.sleep(settings.worker_poll_seconds)
    log.info("worker stopped")


if __name__ == "__main__":
    main()

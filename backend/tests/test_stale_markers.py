from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import StaleMarker
from app.db.session import SessionLocal
from helpers import make_project, pm_headers


def test_stale_marker_records_stage_reason_and_resolution():
    project_id = make_project(pm_headers())["id"]
    with SessionLocal() as db:
        marker = StaleMarker(project_id=project_id, stage="scheduling", reason="Capacity changed")
        db.add(marker)
        db.commit()
        marker_id = marker.id
        assert marker.created_at is not None
        assert marker.resolved_at is None and marker.resolved_by_run is None

    resolved_at = datetime.now(timezone.utc)
    with SessionLocal() as db:
        marker = db.scalar(select(StaleMarker).where(StaleMarker.id == marker_id))
        marker.resolved_at = resolved_at
        marker.resolved_by_run = "orch-run-1"
        db.commit()

    with SessionLocal() as db:
        marker = db.get(StaleMarker, marker_id)
        assert marker.stage == "scheduling"
        assert marker.reason == "Capacity changed"
        assert marker.resolved_at == resolved_at
        assert marker.resolved_by_run == "orch-run-1"

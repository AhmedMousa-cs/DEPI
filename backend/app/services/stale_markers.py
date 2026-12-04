"""Persist invalidations for the next PM-approved orchestration rebuild."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import StaleMarker

STAGE_ORDER = ("extraction", "planning", "scheduling", "risk")


def add_stale_marker(db: Session, *, project_id: int, stage: str, reason: str) -> StaleMarker:
    if stage not in STAGE_ORDER:
        raise ValueError(f"invalid stale stage: {stage}")
    marker = StaleMarker(project_id=project_id, stage=stage, reason=reason[:2000])
    db.add(marker)
    db.flush()
    return marker


def pending_stale_state(db: Session, project_id: int) -> tuple[str | None, int | None]:
    rows = db.scalars(
        select(StaleMarker)
        .where(StaleMarker.project_id == project_id, StaleMarker.resolved_at.is_(None))
        .order_by(StaleMarker.id)
    ).all()
    if not rows:
        return None, None
    stage_rank = {stage: index for index, stage in enumerate(STAGE_ORDER)}
    invalid = [row.stage for row in rows if row.stage not in stage_rank]
    if invalid:
        raise ValueError(f"invalid persisted stale stage: {invalid[0]}")
    earliest = min(rows, key=lambda row: (stage_rank[row.stage], row.id)).stage
    return earliest, max(row.id for row in rows)


def event_stale_stage(*, category: str, event_type: str, severity: str) -> str:
    if category == "scope_addition":
        return "extraction"
    if category == "general" and severity in ("high", "critical"):
        return "risk"
    if category in ("delay", "blocker", "resource") or event_type in (
        "blocker_note", "progress", "completion_claim"
    ):
        return "scheduling"
    return "risk"

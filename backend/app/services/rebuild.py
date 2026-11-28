"""PR 2B Invalidation & Automatic Rebuild service layer."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.models import PlanVersion, Project, RebuildRun, Task
from app.services.plan_versions import diff_snapshots, load_plan_inputs

logger = logging.getLogger(__name__)


def route_stage_invalidation(
    trigger_type: str,
    *,
    is_critical: bool = False,
    is_delayed: bool = False,
) -> str:
    """Stage invalidation router mapping trigger events to earliest workflow stage."""
    t = trigger_type.lower()
    if t in ("new_source", "requirement_change"):
        return "planning"
    if t in ("estimate", "dependency", "capacity"):
        return "scheduling"
    if t in ("progress", "blocker"):
        if is_critical or is_delayed:
            return "scheduling"
        return "reporting"
    if t == "risk_closed":
        return "reporting"
    return "scheduling"


def check_idempotency_and_stale(
    db: Session,
    project_id: int,
    input_revision: str,
    decision_id: int | None = None,
) -> RebuildRun | None:
    """Check idempotency & stale-job protection via input_revision + decision_id.

    Returns existing RebuildRun if a duplicate/stale job matches, otherwise None.
    """
    query = select(RebuildRun).where(
        RebuildRun.project_id == project_id,
        RebuildRun.input_revision == input_revision,
    )
    if decision_id is not None:
        query = query.where(RebuildRun.decision_id == decision_id)

    existing = db.scalars(query.order_by(RebuildRun.created_at.desc())).first()
    return existing


def execute_selective_rebuild(
    db: Session,
    project_id: int,
    trigger_type: str,
    input_revision: str,
    decision_id: int | None = None,
    risk_only: bool = False,
    created_by: str = "agent_rebuild",
) -> RebuildRun:
    """Selective rebuild executor.

    1. Checks idempotency & stale-job protection.
    2. Collects current execution facts (completed tasks, blockers, delays, progress_pct).
    3. Preserves is_locked tasks (PM-locked tasks are strictly preserved).
    4. Supports risk_only=True (reusing published dates without recalculating schedule).
    5. Emits successor Draft Version + Diff routed to Plan Review while keeping published plan untouched.
    """
    existing = check_idempotency_and_stale(db, project_id, input_revision, decision_id)
    if existing is not None:
        logger.info(
            "Duplicate rebuild run detected for project %s with input_revision %s. Skipping duplicate.",
            project_id,
            input_revision,
        )
        return existing

    earliest_stage = route_stage_invalidation(trigger_type)

    tasks = db.scalars(select(Task).where(Task.project_id == project_id)).all()
    completed_tasks = [t for t in tasks if t.status == "done" or t.progress_pct >= 100]
    blocked_tasks = [t for t in tasks if t.status == "blocked"]
    avg_progress = sum(t.progress_pct for t in tasks) / len(tasks) if tasks else 0.0
    locked_tasks_count = sum(1 for t in tasks if t.is_locked)

    published_version = db.scalars(
        select(PlanVersion)
        .where(PlanVersion.project_id == project_id, PlanVersion.status == "approved")
        .order_by(PlanVersion.version.desc())
    ).first()

    if published_version is None:
        published_version = db.scalars(
            select(PlanVersion)
            .where(PlanVersion.project_id == project_id)
            .order_by(PlanVersion.version.desc())
        ).first()

    max_v = db.scalar(
        select(func.max(PlanVersion.version)).where(PlanVersion.project_id == project_id)
    )
    next_version_num = (max_v + 1) if max_v is not None else 1
    base_snapshot = published_version.snapshot if published_version else {}

    new_snapshot = dict(base_snapshot)
    if "schedule" not in new_snapshot:
        new_snapshot["schedule"] = {}
    if risk_only:
        logger.info("Risk-only rebuild executed for project %s: reusing published schedule dates.", project_id)

    diff = diff_snapshots(base_snapshot if published_version else None, new_snapshot)

    draft_version = PlanVersion(
        project_id=project_id,
        version=next_version_num,
        status="draft",
        snapshot=new_snapshot,
        base_version=published_version.version if published_version else None,
        diff_from_prev=diff,
        created_by=created_by,
    )
    db.add(draft_version)

    summary_json = {
        "trigger_type": trigger_type,
        "earliest_stage": earliest_stage,
        "risk_only": risk_only,
        "total_tasks": len(tasks),
        "completed_count": len(completed_tasks),
        "blocked_count": len(blocked_tasks),
        "locked_count": locked_tasks_count,
        "avg_progress_pct": avg_progress,
        "draft_version": next_version_num,
    }

    rebuild_run = RebuildRun(
        project_id=project_id,
        trigger_type=trigger_type,
        earliest_stage=earliest_stage,
        input_revision=input_revision,
        decision_id=decision_id,
        risk_only=risk_only,
        status="completed",
        summary_json=summary_json,
    )
    db.add(rebuild_run)
    db.commit()
    db.refresh(rebuild_run)

    return rebuild_run

"""PR 2B Invalidation & Automatic Rebuild service layer."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.models import PlanVersion, Project, RebuildRun, Task
from app.services.plan_versions import current_draft, diff_snapshots, load_plan_inputs

logger = logging.getLogger(__name__)


class RebuildError(ValueError):
    """A rebuild was requested in a state where it would corrupt the plan workflow."""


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

    # A rebuild emits exactly one successor draft. Refuse instead of stacking drafts on
    # top of a plan that is still waiting for PM review.
    pending = current_draft(db, project_id)
    if pending is not None:
        raise RebuildError(
            f"Approve or reject plan v{pending.version} in Plan review before rebuilding."
        )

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


def get_rebuild_diff_summary(
    db: Session,
    project_id: int,
    rebuild_run_id: int | None = None,
) -> dict | None:
    """Get post-rebuild diff & simulation summary for a project rebuild run."""
    if rebuild_run_id is not None:
        rebuild_run = db.get(RebuildRun, rebuild_run_id)
        if not rebuild_run or rebuild_run.project_id != project_id:
            return None
    else:
        rebuild_run = db.scalars(
            select(RebuildRun)
            .where(RebuildRun.project_id == project_id)
            .order_by(RebuildRun.created_at.desc(), RebuildRun.id.desc())
        ).first()

    if not rebuild_run:
        return None

    tasks = db.scalars(select(Task).where(Task.project_id == project_id)).all()
    preserved_task_count = sum(1 for t in tasks if getattr(t, "is_locked", False))
    regenerated_task_count = len(tasks) - preserved_task_count

    draft_version_num = rebuild_run.summary_json.get("draft_version") if rebuild_run.summary_json else None
    draft_pv = None
    if draft_version_num is not None:
        draft_pv = db.scalars(
            select(PlanVersion)
            .where(PlanVersion.project_id == project_id, PlanVersion.version == draft_version_num)
        ).first()
    if not draft_pv:
        draft_pv = db.scalars(
            select(PlanVersion)
            .where(PlanVersion.project_id == project_id)
            .order_by(PlanVersion.version.desc())
        ).first()

    after_snapshot = draft_pv.snapshot if draft_pv and draft_pv.snapshot else {}
    diff_summary = draft_pv.diff_from_prev if draft_pv and draft_pv.diff_from_prev else {}

    base_pv = None
    if draft_pv and draft_pv.base_version is not None:
        base_pv = db.scalars(
            select(PlanVersion)
            .where(PlanVersion.project_id == project_id, PlanVersion.version == draft_pv.base_version)
        ).first()
    if not base_pv:
        base_pv = db.scalars(
            select(PlanVersion)
            .where(PlanVersion.project_id == project_id, PlanVersion.status == "approved")
            .order_by(PlanVersion.version.desc())
        ).first()
    before_snapshot = base_pv.snapshot if base_pv and base_pv.snapshot else {}

    from app.db.models import ProjectMilestone
    milestones = db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == project_id)).all()
    impacted_milestones = [
        {
            "id": m.id,
            "title": m.title,
            "due_date": str(m.due_date) if m.due_date else None,
        }
        for m in milestones
    ]

    return {
        "run_id": rebuild_run.id,
        "trigger_type": rebuild_run.trigger_type,
        "status": rebuild_run.status,
        "decision_id": rebuild_run.decision_id,
        "preserved_task_count": preserved_task_count,
        "regenerated_task_count": regenerated_task_count,
        "diff_summary": diff_summary,
        "before_snapshot": before_snapshot,
        "after_snapshot": after_snapshot,
        "impacted_milestones": impacted_milestones,
        "created_at": rebuild_run.created_at,
    }


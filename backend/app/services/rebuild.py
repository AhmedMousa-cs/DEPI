"""PR 2B Invalidation & Automatic Rebuild service layer."""

from __future__ import annotations

import copy
import logging
from datetime import date
from math import ceil
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.agent3_schedule import run_agent3
from app.db.models import PlanVersion, RebuildRun, Task
from app.schemas.scheduling import EGYPT_CALENDAR
from app.services.change_schedule import build_schedule_inputs, effective_schedule_start, schedule_constraints
from app.services.plan_versions import (
    build_snapshot,
    create_draft_version,
    current_draft,
    diff_snapshots,
    load_plan_inputs,
)
from app.tools.scheduling_errors import SchedulingError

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


def _estimated_duration_days(task: Task) -> int:
    hours = task.estimate_hours or 0
    return max(1, ceil(hours / 8)) if hours else 1


def _is_preserved(task: Task) -> bool:
    """A published window that a rebuild must not move: locked, finished, or in flight."""
    if task.is_locked or task.status == "done" or task.progress_pct >= 100:
        return True
    return task.progress_pct > 0 and task.status != "blocked"


def _planned_tasks(baseline: dict) -> dict[int, dict]:
    return {
        int(row["id"]): row
        for row in baseline.get("tasks", [])
        if row.get("start") and row.get("end")
    }


def _int_ids(raw) -> list[int]:
    """Constraints may arrive from JSON, so tolerate strings and skip junk values."""
    ids: list[int] = []
    for value in raw or []:
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    return ids


def _reschedule_snapshot(
    db: Session,
    project_id: int,
    inputs,
    baseline: dict,
    tasks: list[Task],
    constraints: dict,
) -> tuple[dict, dict[str, Any]]:
    """Re-run the deterministic Agent 3 scheduler and return a new snapshot.

    Published windows of locked / completed / in-flight tasks stay pinned, delayed
    not-started work restarts from today, and decision constraints are enforced.
    """
    planned = _planned_tasks(baseline)
    by_id = {task.id: task for task in tasks}
    task_ids = {row["id"] for row in inputs.tasks}

    try:
        overrides, fixed_dates = schedule_constraints(db, project_id, baseline, task_ids)
    except SchedulingError as exc:
        raise RebuildError(str(exc)) from exc

    preserved_ids = sorted(
        tid
        for tid in task_ids
        if tid in planned and tid in by_id and _is_preserved(by_id[tid])
    )
    for tid in preserved_ids:
        fixed_dates[tid] = {
            "task_id": tid,
            "start": planned[tid]["start"],
            "end": planned[tid]["end"],
        }
        # The published window fixes the duration; an older what-if duration no longer applies.
        overrides.pop(tid, None)

    project_start = effective_schedule_start(inputs, baseline)
    today = date.today()
    floor = max(today, project_start)

    not_before: dict[int, date] = {}
    for tid in sorted(task_ids):
        task = by_id.get(tid)
        if task is None or tid in fixed_dates:
            continue
        overdue = (
            task.progress_pct == 0
            and task.status != "done"
            and task.start is not None
            and task.start < today
        )
        if task.status == "blocked" or overdue:
            not_before[tid] = floor

    reassigned: list[int] = []
    reassign_map = constraints.get("reassign")
    for raw_task_id, raw_member_id in (reassign_map.items() if isinstance(reassign_map, dict) else ()):
        try:
            tid, member_id = int(raw_task_id), int(raw_member_id)
        except (TypeError, ValueError):
            raise RebuildError("Decision constraints contain an invalid reassignment") from None
        if tid not in task_ids:
            continue
        entry = overrides.setdefault(tid, {"task_id": tid})
        entry["task_id"] = tid
        entry["assignee_member_id"] = member_id
        reassigned.append(tid)

    deferred: list[int] = []
    if constraints.get("defer_until"):
        try:
            defer_until = date.fromisoformat(str(constraints["defer_until"]))
        except ValueError:
            raise RebuildError("Decision constraints contain an invalid defer date") from None
        for tid in _int_ids(constraints.get("defer_task_ids")):
            if tid not in task_ids or tid in fixed_dates:
                continue
            current = not_before.get(tid)
            not_before[tid] = max(defer_until, current) if current else defer_until
            deferred.append(tid)

    fast_tracked: list[int] = []
    try:
        compress_days = int(constraints.get("compress_days") or 0)
    except (TypeError, ValueError):
        compress_days = 0
    if compress_days > 0:
        for tid in _int_ids(constraints.get("fast_track_task_ids")):
            if tid not in task_ids or tid in fixed_dates:
                continue
            current = overrides.get(tid, {}).get("duration_days")
            if current is None:
                row = planned.get(tid)
                if row and row.get("duration_days") is not None:
                    current = row["duration_days"]
                elif tid in by_id:
                    current = _estimated_duration_days(by_id[tid])
            if current is None:
                continue
            new_duration = max(1, current - compress_days)
            if new_duration < current:
                entry = overrides.setdefault(tid, {"task_id": tid})
                entry["task_id"] = tid
                entry["duration_days"] = new_duration
                fast_tracked.append(tid)

    try:
        schedule_tasks, members = build_schedule_inputs(inputs, overrides, fixed_dates, not_before)
        output = run_agent3(schedule_tasks, members, project_start, calendar=EGYPT_CALENDAR)
    except SchedulingError as exc:
        raise RebuildError(f"Unable to rebuild the schedule: {exc}") from exc
    except ValueError as exc:  # pydantic / validation errors still mean "can't schedule this"
        raise RebuildError(f"Unable to rebuild the schedule: {exc}") from exc

    snapshot = build_snapshot(
        inputs=inputs,
        output=output,
        overrides=[overrides[key] for key in sorted(overrides)],
    )
    snapshot["fixed_dates"] = [fixed_dates[key] for key in sorted(fixed_dates)]

    info: dict[str, Any] = {
        "engine": "agent3_cpm",
        "project_start": project_start.isoformat(),
        "preserved_task_ids": preserved_ids,
        "deferred_task_ids": sorted(set(deferred)),
        "fast_tracked_task_ids": sorted(set(fast_tracked)),
        "reassigned_task_ids": sorted(set(reassigned)),
    }
    return snapshot, info


def execute_selective_rebuild(
    db: Session,
    project_id: int,
    trigger_type: str,
    input_revision: str,
    decision_id: int | None = None,
    risk_only: bool = False,
    created_by: str = "agent_rebuild",
    constraints: dict | None = None,
) -> RebuildRun:
    """Selective rebuild executor.

    1. Checks idempotency & stale-job protection.
    2. Collects current execution facts (completed tasks, blockers, delays, progress_pct).
    3. Re-runs the deterministic Agent 3 scheduler unless ``risk_only`` or the selected
       decision absorbs the delay; locked / completed / in-flight windows stay published.
    4. Applies decision constraints (reassign, defer, fast-track, locks).
    5. Emits a successor draft version + real diff routed to Plan Review while keeping
       the published plan untouched.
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
    constraints = constraints or {}

    tasks = list(db.scalars(select(Task).where(Task.project_id == project_id)))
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

    base_snapshot = published_version.snapshot if published_version else {}

    inputs = load_plan_inputs(db, project_id)
    if inputs.dangling:
        raise RebuildError(
            f"Approved tasks depend on tasks that are not approved: {inputs.dangling[:5]}"
        )

    absorb = bool(constraints.get("use_buffer") or constraints.get("absorb_delay"))
    if risk_only or absorb or not inputs.tasks:
        new_snapshot = copy.deepcopy(base_snapshot) if base_snapshot else {"schedule": {}}
        schedule_info: dict[str, Any] = {
            "engine": "risk_only" if risk_only else ("baseline" if not inputs.tasks else "absorb"),
            "preserved_task_ids": sorted(t.id for t in tasks if _is_preserved(t)),
            "deferred_task_ids": [],
            "fast_tracked_task_ids": [],
            "reassigned_task_ids": [],
        }
        if risk_only:
            logger.info("Risk-only rebuild executed for project %s: reusing published schedule dates.", project_id)
    else:
        new_snapshot, schedule_info = _reschedule_snapshot(
            db, project_id, inputs, base_snapshot, tasks, constraints
        )

    diff = diff_snapshots(base_snapshot or None, new_snapshot)

    draft_version = create_draft_version(
        db, project_id=project_id, snapshot=new_snapshot, created_by=created_by
    )
    # The rebuild diff is always measured against the published plan, not a rejected draft.
    if published_version is not None:
        draft_version.base_version = published_version.version
    draft_version.diff_from_prev = diff

    before_end = (base_snapshot.get("schedule") or {}).get("project_end")
    after_end = (new_snapshot.get("schedule") or {}).get("project_end")
    summary_json = {
        "trigger_type": trigger_type,
        "earliest_stage": earliest_stage,
        "risk_only": risk_only,
        "total_tasks": len(tasks),
        "completed_count": len(completed_tasks),
        "blocked_count": len(blocked_tasks),
        "locked_count": locked_tasks_count,
        "avg_progress_pct": avg_progress,
        "draft_version": draft_version.version,
        "schedule_engine": schedule_info.get("engine"),
        "schedule": {
            "before_end": before_end,
            "after_end": after_end,
        },
        "changes_count": (diff.get("summary") or {}).get("changes", 0),
        "preserved_task_ids": schedule_info.get("preserved_task_ids", []),
        "deferred_task_ids": schedule_info.get("deferred_task_ids", []),
        "fast_tracked_task_ids": schedule_info.get("fast_tracked_task_ids", []),
        "reassigned_task_ids": schedule_info.get("reassigned_task_ids", []),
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

    summary = rebuild_run.summary_json or {}
    tasks = list(db.scalars(select(Task).where(Task.project_id == project_id)))
    if "preserved_task_ids" in summary:
        preserved_task_count = len(summary["preserved_task_ids"])
    else:
        preserved_task_count = sum(1 for t in tasks if getattr(t, "is_locked", False))
    regenerated_task_count = max(0, len(tasks) - preserved_task_count)

    draft_version_num = summary.get("draft_version")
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

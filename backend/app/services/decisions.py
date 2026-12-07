"""PR 3A Decisions & Structured Options Service layer."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from math import ceil
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Decision, Project, ProjectMilestone, Task, TeamMember
from app.schemas.scheduling import EGYPT_CALENDAR
from app.services.plan_versions import current_approved
from app.services.rebuild import execute_selective_rebuild

logger = logging.getLogger(__name__)


def get_project_decision_memory(db: Session, project_id: int, limit: int = 5) -> list[dict[str, Any]]:
    """Retrieve past PM decisions for a project to enrich decision options."""
    query = (
        select(Decision)
        .where(Decision.project_id == project_id)
        .order_by(Decision.decided_at.desc())
        .limit(limit)
    )
    decisions = db.scalars(query).all()
    memory = []
    for d in decisions:
        memory.append({
            "id": d.id,
            "title": d.title or d.decision,
            "rationale": d.reason,
            "chosen_option_key": d.chosen_option_key,
            "status": d.status,
            "decided_at": d.decided_at.isoformat() if d.decided_at else None,
        })
    return memory


def _estimated_duration_days(task: Task) -> int:
    hours = task.estimate_hours or 0
    return max(1, ceil(hours / 8)) if hours else 1


def _working_days_between(start: date | None, end: date | None) -> int:
    if start is None or end is None or end <= start:
        return 0
    days = 0
    cursor = start + timedelta(days=1)
    while cursor <= end:
        if EGYPT_CALENDAR.is_working_day(cursor):
            days += 1
        cursor += timedelta(days=1)
    return days


def _plan_facts(db: Session, project_id: int):
    """Everything the option engine reasons about: published plan, live tasks, team, milestones."""
    approved = current_approved(db, project_id)
    baseline = approved.snapshot if approved is not None else {}
    project = db.get(Project, project_id)
    tasks = list(
        db.scalars(
            select(Task).where(Task.project_id == project_id, Task.review_status == "approved")
        )
    )
    members = list(
        db.scalars(
            select(TeamMember).where(TeamMember.project_id == project_id).order_by(TeamMember.id)
        )
    )
    milestones = list(
        db.scalars(
            select(ProjectMilestone)
            .where(ProjectMilestone.project_id == project_id, ProjectMilestone.status == "pending")
            .order_by(ProjectMilestone.due_date.asc().nulls_last(), ProjectMilestone.id)
        )
    )
    return baseline, project, tasks, members, milestones


def generate_decision_options(
    db: Session,
    project_id: int,
    context_type: str,
    context_id: int | None = None,
    summary: str = "",
) -> list[dict[str, Any]]:
    """Deterministically generate structured recovery options from the project's real data.

    Options: absorb_delay, reassign_load, defer_to_milestone, fast_track. Every option
    carries computed impact numbers, a feasibility flag, the affected task ids, and the
    exact constraints a rebuild will enforce.
    """
    past_memory = get_project_decision_memory(db, project_id, limit=3)
    baseline, project, tasks, members, milestones = _plan_facts(db, project_id)

    today = date.today()
    active = [t for t in tasks if t.status != "done" and t.progress_pct < 100]
    critical_ids = {int(x) for x in (baseline.get("schedule") or {}).get("critical_task_ids", [])}

    blocked = [t for t in active if t.status == "blocked"]
    overdue = [t for t in active if t.end is not None and t.end < today]
    critical_active = [t for t in active if t.id in critical_ids]
    affected = sorted(blocked or overdue or critical_active or active, key=lambda t: t.id)
    affected_ids = [t.id for t in affected]

    planned_end_raw = (baseline.get("schedule") or {}).get("project_end")
    planned_end = date.fromisoformat(planned_end_raw) if planned_end_raw else None
    deadline = project.end_date if project is not None else None
    buffer_days = _working_days_between(planned_end, deadline)
    if buffer_days <= 0 and baseline:
        active_ids = {t.id for t in active}
        buffer_days = max(
            (
                int(row.get("total_float") or 0)
                for row in baseline.get("tasks", [])
                if int(row.get("id", 0)) in active_ids
            ),
            default=0,
        )
    absorb_feasible = buffer_days > 0

    load_hours: dict[int | None, float] = {}
    for task in active:
        load_hours[task.assignee_member_id] = load_hours.get(task.assignee_member_id, 0.0) + (
            task.estimate_hours or 0
        )

    def load_ratio(member: TeamMember) -> float:
        capacity = member.capacity_hours_per_week or 40
        return load_hours.get(member.id, 0.0) / capacity

    least_loaded = min(members, key=lambda m: (load_ratio(m), m.id)) if members else None

    reassign: dict[str, int] = {}
    if least_loaded is not None and len(members) > 1:
        for task in affected:
            if task.is_locked or task.status == "done" or task.assignee_member_id == least_loaded.id:
                continue
            reassign[str(task.id)] = least_loaded.id
    reassign_feasible = bool(reassign)

    upcoming = [m for m in milestones if m.due_date is not None]
    milestone = upcoming[0] if upcoming else None
    defer_ids = [
        t.id
        for t in active
        if not t.is_locked and t.status == "todo" and t.id not in critical_ids
    ][:10]
    defer_feasible = milestone is not None and bool(defer_ids)

    fast_ids = [
        t.id
        for t in active
        if not t.is_locked
        and (not critical_ids or t.id in critical_ids)
        and _estimated_duration_days(t) >= 2
    ][:10]
    fast_feasible = bool(fast_ids)

    options = [
        {
            "key": "absorb_delay",
            "title": "Absorb Delay in Buffer",
            "impact_summary": (
                f"{len(affected_ids)} task(s) at risk; {buffer_days} working day(s) of buffer remain "
                f"before the project deadline ({deadline.isoformat() if deadline else 'not set'})."
                if absorb_feasible
                else f"No schedule buffer remains before the project deadline "
                     f"({deadline.isoformat() if deadline else 'not set'}); absorbing would move the end date."
            ),
            "recommended_trigger_type": "progress",
            "constraints": {"use_buffer": True, "shift_end": False, "buffer_days": buffer_days},
            "feasible": absorb_feasible,
            "affected_task_ids": affected_ids,
        },
        {
            "key": "reassign_load",
            "title": "Reassign Task Load",
            "impact_summary": (
                f"Move {len(reassign)} task(s) to {least_loaded.name} "
                f"({load_ratio(least_loaded):.0%} loaded, "
                f"{least_loaded.capacity_hours_per_week:g}h/week capacity)."
                if reassign_feasible and least_loaded is not None
                else (
                    "Affected tasks are already on the least-loaded team member."
                    if members
                    else "No team members are assigned to this project yet."
                )
            ),
            "recommended_trigger_type": "capacity",
            "constraints": {"reassign": reassign} if reassign_feasible else {},
            "feasible": reassign_feasible,
            "affected_task_ids": [int(k) for k in reassign] if reassign else affected_ids,
        },
        {
            "key": "defer_to_milestone",
            "title": "Defer Non-Critical Tasks to Milestone",
            "impact_summary": (
                f"Push {len(defer_ids)} non-critical task(s) to milestone '{milestone.title}' "
                f"due {milestone.due_date.isoformat()}."
                if defer_feasible and milestone is not None
                else (
                    f"No non-critical not-started work can move to '{milestone.title}'."
                    if milestone is not None
                    else "No upcoming milestone with a due date is available to defer work to."
                )
            ),
            "recommended_trigger_type": "dependency",
            "constraints": (
                {"defer_task_ids": defer_ids, "defer_until": milestone.due_date.isoformat()}
                if defer_feasible and milestone is not None
                else {}
            ),
            "feasible": defer_feasible,
            "affected_task_ids": defer_ids or affected_ids,
        },
        {
            "key": "fast_track",
            "title": "Fast-Track & Parallelize",
            "impact_summary": (
                f"Compress {len(fast_ids)} critical-path task(s) by 1 working day each to "
                f"recover schedule velocity."
                if fast_feasible
                else "No critical-path task has a compressible duration (2+ working days)."
            ),
            "recommended_trigger_type": "blocker",
            "constraints": (
                {"fast_track_task_ids": fast_ids, "compress_days": 1} if fast_feasible else {}
            ),
            "feasible": fast_feasible,
            "affected_task_ids": fast_ids or affected_ids,
        },
    ]

    if past_memory:
        logger.info("Enriched decision options with %d past PM decisions for project %s", len(past_memory), project_id)

    return options


def record_pm_decision(
    db: Session,
    project_id: int,
    title: str,
    rationale: str,
    chosen_option_key: str,
    options: list[dict[str, Any]] | None = None,
    constraints: dict[str, Any] | None = None,
    source_event_id: int | None = None,
    source_change_id: int | None = None,
    created_by: int | str | None = None,
    subject_type: str = "project",
) -> Decision:
    """Saves the PM decision record in decisions."""
    decided_by_id = None
    if isinstance(created_by, int):
        decided_by_id = created_by
    elif isinstance(created_by, str) and created_by.isdigit():
        decided_by_id = int(created_by)

    decision = Decision(
        project_id=project_id,
        subject_type=subject_type,
        subject_id=project_id,
        title=title,
        reason=rationale,
        decision=chosen_option_key,
        chosen_option_key=chosen_option_key,
        options_json=options,
        constraints_json=constraints,
        source_event_id=source_event_id,
        source_change_id=source_change_id,
        decided_by=decided_by_id,
        status="recorded",
    )
    db.add(decision)
    db.commit()
    db.refresh(decision)
    return decision


def apply_decision_and_rebuild(
    db: Session,
    project_id: int,
    decision_id: int,
    input_revision: str | None = None,
) -> Any:
    """Enforce the decision's constraints, rebuild the plan, then mark the decision applied.

    The decision is only marked ``applied`` after the rebuild stages a draft successfully,
    so a failed rebuild never leaves a decision claiming to be enforced.
    """
    from app.services import plan_versions

    decision = db.get(Decision, decision_id)
    if not decision or decision.project_id != project_id:
        raise ValueError(f"Decision with id {decision_id} not found.")
    if decision.status == "applied":
        raise ValueError(f"Decision {decision_id} is already applied.")

    # A rebuild stages a new draft plan version. Refuse while another draft is awaiting
    # review, so a decision can never create a second draft or overwrite the review.
    pending = plan_versions.current_draft(db, project_id)
    if pending is not None:
        raise ValueError(
            f"Approve or reject plan v{pending.version} in Plan review before applying a decision."
        )

    constraints = decision.constraints_json if isinstance(decision.constraints_json, dict) else {}

    lock_ids = set(constraints.get("locked_task_ids") or []) | set(constraints.get("lock_task_ids") or [])
    if lock_ids:
        for task in db.scalars(
            select(Task).where(Task.id.in_(lock_ids), Task.project_id == project_id)
        ).all():
            task.is_locked = True
            task.locked_by_pm = True
        db.flush()

    reassign = constraints.get("reassign") or {}
    if reassign:
        member_ids = set(
            db.scalars(select(TeamMember.id).where(TeamMember.project_id == project_id))
        )
        for raw_task_id, raw_member_id in reassign.items():
            try:
                task_id, member_id = int(raw_task_id), int(raw_member_id)
            except (TypeError, ValueError):
                raise ValueError("The decision contains an invalid reassignment.") from None
            if member_id not in member_ids:
                raise ValueError(f"Member {member_id} is not on this project's team.")
            task = db.get(Task, task_id)
            if not task or task.project_id != project_id:
                raise ValueError(f"Task {task_id} is not part of this project.")
            if task.is_locked or task.status == "done":
                continue
            task.assignee_member_id = member_id
        # get_db() runs with autoflush=False, so persist before the rebuild reloads inputs.
        db.flush()

    trigger_type = "progress"
    if decision.chosen_option_key == "reassign_load":
        trigger_type = "capacity"
    elif decision.chosen_option_key == "defer_to_milestone":
        trigger_type = "dependency"
    elif decision.chosen_option_key == "fast_track":
        trigger_type = "blocker"

    rev = input_revision or f"decision-{decision.id}"
    run = execute_selective_rebuild(
        db=db,
        project_id=project_id,
        trigger_type=trigger_type,
        input_revision=rev,
        decision_id=decision.id,
        constraints=constraints,
    )

    decision.status = "applied"
    db.commit()
    db.refresh(decision)
    return run

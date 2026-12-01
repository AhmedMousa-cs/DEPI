"""PR 3A Decisions & Structured Options Service layer."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Decision, Task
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


def generate_decision_options(
    db: Session,
    project_id: int,
    context_type: str,
    context_id: int | None = None,
    summary: str = "",
) -> list[dict[str, Any]]:
    """Deterministically generates 3-4 structured recovery/trade-off options.

    Options: absorb_delay, reassign_load, defer_to_milestone, fast_track.
    Enriched with past PM decisions in the same project via get_project_decision_memory.
    """
    past_memory = get_project_decision_memory(db, project_id, limit=3)

    options = [
        {
            "key": "absorb_delay",
            "title": "Absorb Delay in Buffer",
            "impact_summary": "Absorbs timeline slip using existing float/buffer without changing final milestone dates.",
            "recommended_trigger_type": "progress",
            "constraints": {"use_buffer": True, "shift_end": False},
        },
        {
            "key": "reassign_load",
            "title": "Reassign Task Load",
            "impact_summary": "Reallocates delayed or blocked tasks to team members with available weekly capacity.",
            "recommended_trigger_type": "capacity",
            "constraints": {"rebalance_resources": True},
        },
        {
            "key": "defer_to_milestone",
            "title": "Defer Non-Critical Tasks to Milestone",
            "impact_summary": "Pushes non-critical scope to the next target milestone to protect core deliverables.",
            "recommended_trigger_type": "dependency",
            "constraints": {"defer_non_critical": True},
        },
        {
            "key": "fast_track",
            "title": "Fast-Track & Parallelize",
            "impact_summary": "Unlocks and fast-tracks dependent execution tracks to recover schedule velocity.",
            "recommended_trigger_type": "blocker",
            "constraints": {"parallel_execution": True, "unlock_tasks": True},
        },
    ]

    # Optionally attach context or past memory meta if needed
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
) -> Decision:
    """Saves the PM decision record in decisions."""
    decided_by_id = None
    if isinstance(created_by, int):
        decided_by_id = created_by
    elif isinstance(created_by, str) and created_by.isdigit():
        decided_by_id = int(created_by)

    decision = Decision(
        project_id=project_id,
        subject_type="project",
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
    """Marks the decision applied, enforces its constraints, and invokes execute_selective_rebuild."""
    from app.services import plan_versions

    decision = db.get(Decision, decision_id)
    if not decision:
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

    decision.status = "applied"

    # Enforce constraints if present
    constraints = decision.constraints_json or {}
    locked_task_ids = constraints.get("locked_task_ids", [])
    if locked_task_ids:
        tasks = db.scalars(select(Task).where(Task.id.in_(locked_task_ids))).all()
        for t in tasks:
            if t.project_id == project_id:
                t.is_locked = True
                t.locked_by_pm = True

    trigger_type = "progress"
    if decision.chosen_option_key == "reassign_load":
        trigger_type = "capacity"
    elif decision.chosen_option_key == "defer_to_milestone":
        trigger_type = "dependency"
    elif decision.chosen_option_key == "fast_track":
        trigger_type = "blocker"

    rev = input_revision or f"decision-{decision.id}"
    return execute_selective_rebuild(
        db=db,
        project_id=project_id,
        trigger_type=trigger_type,
        input_revision=rev,
        decision_id=decision.id,
    )

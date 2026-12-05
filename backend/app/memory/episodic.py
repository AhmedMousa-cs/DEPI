"""Episodic memory (M4): PM corrections as few-shot guidance for a later agent run on the
SAME project. Scoped strictly by project_id — never cross-project (that is a separate,
secondary M7 feature per the blueprint, not implemented here).

This reads only rows the PM has already decided on (locked_by_pm=True with a comment);
it never reads drafts, and it is never treated as currently-approved project fact by the
caller — it is example data for the model, clearly labelled as such in the prompt.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Requirement, UserStory

MAX_EXAMPLES = 10


def get_requirement_corrections(db: Session, project_id: int, limit: int = 5) -> list[dict]:
    """Most recent PM-decided requirements that carry a reason, newest first.

    Only `locked_by_pm=True` rows with a non-null `pm_comment` qualify: a plain approval
    with no comment teaches the model nothing, so it is excluded on purpose.
    """
    limit = max(1, min(limit, MAX_EXAMPLES))
    rows = db.scalars(
        select(Requirement)
        .where(
            Requirement.project_id == project_id,
            Requirement.locked_by_pm.is_(True),
            Requirement.pm_comment.is_not(None),
        )
        .order_by(Requirement.reviewed_at.desc().nulls_last(), Requirement.id.desc())
        .limit(limit)
    ).all()
    return [
        {"text": r.text, "type": r.type, "decision": r.status, "pm_comment": r.pm_comment}
        for r in rows
    ]


def get_story_corrections(db: Session, project_id: int, limit: int = 5) -> list[dict]:
    """Same pattern for Agent 2's user_stories (used by the planning stage)."""
    limit = max(1, min(limit, MAX_EXAMPLES))
    rows = db.scalars(
        select(UserStory)
        .where(
            UserStory.project_id == project_id,
            UserStory.locked_by_pm.is_(True),
            UserStory.pm_comment.is_not(None),
        )
        .order_by(UserStory.reviewed_at.desc().nulls_last(), UserStory.id.desc())
        .limit(limit)
    ).all()
    return [
        {"text": r.text, "decision": r.review_status, "pm_comment": r.pm_comment}
        for r in rows
    ]

"""execution_events: blocker resolution tracking

Revision ID: a9c4e2f7b1d3
Revises: f1a2b3c4d5e6
Create Date: 2026-12-04
"""
import sqlalchemy as sa
from alembic import op

revision = "a9c4e2f7b1d3"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("execution_events", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("execution_events", sa.Column("resolved_by", sa.String(length=100), nullable=True))
    op.create_index(
        "ix_execution_events_unresolved_blocker",
        "execution_events",
        ["project_id", "target_task_id"],
        postgresql_where=sa.text(
            "event_type IN ('blocker', 'blocker_note') AND resolved_at IS NULL"
        ),
    )


def downgrade() -> None:
    op.drop_index("ix_execution_events_unresolved_blocker", table_name="execution_events")
    op.drop_column("execution_events", "resolved_by")
    op.drop_column("execution_events", "resolved_at")

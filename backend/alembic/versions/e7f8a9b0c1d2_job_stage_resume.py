"""job parking, resume payloads, and stage-local retry state

Revision ID: e7f8a9b0c1d2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa


revision = "e7f8a9b0c1d2"
down_revision = "e6f7a8b9c0d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("current_stage", sa.String(length=50), nullable=True))
    op.add_column(
        "jobs", sa.Column("stage_attempts", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("jobs", sa.Column("resume_payload", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "resume_payload")
    op.drop_column("jobs", "stage_attempts")
    op.drop_column("jobs", "current_stage")

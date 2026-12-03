"""orchestrator origin keys and stale markers

Revision ID: e6f7a8b9c0d1
Revises: d4e5f6a7b8c9
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa


revision = "e6f7a8b9c0d1"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plan_versions", sa.Column("origin_key", sa.String(length=160), nullable=True))
    op.create_unique_constraint(
        "uq_plan_versions_project_origin_key", "plan_versions", ["project_id", "origin_key"]
    )
    op.create_table(
        "stale_markers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(length=30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by_run", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_stale_markers_open_project_stage",
        "stale_markers",
        ["project_id", "stage", "id"],
        postgresql_where=sa.text("resolved_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_stale_markers_open_project_stage", table_name="stale_markers")
    op.drop_table("stale_markers")
    op.drop_constraint("uq_plan_versions_project_origin_key", "plan_versions", type_="unique")
    op.drop_column("plan_versions", "origin_key")

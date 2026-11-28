"""Add decision options and memory additive columns.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
"""
import sqlalchemy as sa
from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("decisions", sa.Column("title", sa.String(255), nullable=True))
    op.add_column("decisions", sa.Column("options_json", sa.JSON(), nullable=True))
    op.add_column("decisions", sa.Column("chosen_option_key", sa.String(50), nullable=True))
    op.add_column("decisions", sa.Column("constraints_json", sa.JSON(), nullable=True))
    op.add_column("decisions", sa.Column("source_event_id", sa.Integer(), sa.ForeignKey("execution_events.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_decisions_source_event_id", "decisions", ["source_event_id"])
    op.add_column("decisions", sa.Column("source_change_id", sa.Integer(), sa.ForeignKey("change_requests.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_decisions_source_change_id", "decisions", ["source_change_id"])
    op.add_column("decisions", sa.Column("status", sa.String(20), nullable=False, server_default="recorded"))
    op.create_index("ix_decisions_status", "decisions", ["status"])


def downgrade() -> None:
    op.drop_index("ix_decisions_status", table_name="decisions")
    op.drop_column("decisions", "status")
    op.drop_index("ix_decisions_source_change_id", table_name="decisions")
    op.drop_column("decisions", "source_change_id")
    op.drop_index("ix_decisions_source_event_id", table_name="decisions")
    op.drop_column("decisions", "source_event_id")
    op.drop_column("decisions", "constraints_json")
    op.drop_column("decisions", "chosen_option_key")
    op.drop_column("decisions", "options_json")
    op.drop_column("decisions", "title")

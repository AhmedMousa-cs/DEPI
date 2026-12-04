"""jobs.lease_id: fencing token against stale-worker double execution

Revision ID: f1a2b3c4d5e6
Revises: e7f8a9b0c1d2
Create Date: 2026-12-04
"""
import sqlalchemy as sa
from alembic import op

revision = "f1a2b3c4d5e6"
down_revision = "e7f8a9b0c1d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("lease_id", sa.String(length=36), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "lease_id")

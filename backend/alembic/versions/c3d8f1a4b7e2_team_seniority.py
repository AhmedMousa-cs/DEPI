"""team_members.seniority: recorded seniority level

Revision ID: c3d8f1a4b7e2
Revises: b7d1e4f2a6c9
Create Date: 2026-12-11

Adds a nullable seniority label (Junior/Mid/Senior/Lead) next to the role title.
It is a recorded fact about the person, not an assessed competence score.
"""
import sqlalchemy as sa
from alembic import op

revision = "c3d8f1a4b7e2"
down_revision = "b7d1e4f2a6c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("team_members", sa.Column("seniority", sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column("team_members", "seniority")

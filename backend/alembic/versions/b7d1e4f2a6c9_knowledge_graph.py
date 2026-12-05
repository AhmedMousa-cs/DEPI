"""knowledge graph tables

Revision ID: b7d1e4f2a6c9
Revises: a9c4e2f7b1d3
Create Date: 2026-12-05

Adds the project-scoped relational graph: knowledge_nodes, knowledge_edges and the
knowledge_extraction_runs bookkeeping table. No new infrastructure and no pgvector usage.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b7d1e4f2a6c9"
down_revision = "a9c4e2f7b1d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_nodes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("node_type", sa.String(length=30), nullable=False),
        sa.Column("entity_table", sa.String(length=50), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("label", sa.String(length=300), nullable=False),
        sa.Column("canonical_key", sa.String(length=400), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id", "node_type", "canonical_key",
            name="uq_knowledge_nodes_project_type_key",
        ),
    )
    op.create_index("ix_knowledge_nodes_project_id", "knowledge_nodes", ["project_id"])
    op.create_index(
        "ix_knowledge_nodes_project_type", "knowledge_nodes", ["project_id", "node_type"]
    )
    op.create_index("ix_knowledge_nodes_entity", "knowledge_nodes", ["entity_table", "entity_id"])

    op.create_table(
        "knowledge_edges",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("source_node_id", sa.Integer(), nullable=False),
        sa.Column("target_node_id", sa.Integer(), nullable=False),
        sa.Column("relation_type", sa.String(length=40), nullable=False),
        sa.Column("extraction_method", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Float(), server_default=sa.text("1.0"), nullable=False),
        sa.Column(
            "verification_status",
            sa.String(length=20),
            server_default=sa.text("'verified'"),
            nullable=False,
        ),
        sa.Column("evidence_source_id", sa.Integer(), nullable=True),
        sa.Column("evidence_text", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=60), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_node_id <> target_node_id", name="ck_knowledge_edges_no_self_loop"
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_node_id"], ["knowledge_nodes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["target_node_id"], ["knowledge_nodes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["evidence_source_id"], ["sources.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_node_id", "target_node_id", "relation_type",
            name="uq_knowledge_edges_triple",
        ),
    )
    op.create_index("ix_knowledge_edges_project_id", "knowledge_edges", ["project_id"])
    op.create_index("ix_knowledge_edges_source", "knowledge_edges", ["source_node_id"])
    op.create_index("ix_knowledge_edges_target", "knowledge_edges", ["target_node_id"])
    op.create_index(
        "ix_knowledge_edges_project_relation",
        "knowledge_edges",
        ["project_id", "relation_type"],
    )
    op.create_index(
        "ix_knowledge_edges_candidate",
        "knowledge_edges",
        ["verification_status"],
        postgresql_where=sa.text("verification_status = 'candidate'"),
    )

    op.create_table(
        "knowledge_extraction_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("trigger", sa.String(length=40), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'running'"), nullable=False
        ),
        sa.Column("nodes_created", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("edges_created", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_knowledge_extraction_runs_project_id", "knowledge_extraction_runs", ["project_id"]
    )


def downgrade() -> None:
    op.drop_table("knowledge_extraction_runs")
    op.drop_table("knowledge_edges")
    op.drop_table("knowledge_nodes")

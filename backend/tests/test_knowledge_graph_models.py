"""Phase 1: knowledge graph tables enforce uniqueness, self-loops and project cascade."""
from __future__ import annotations

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.db.models import KnowledgeEdge, KnowledgeExtractionRun, KnowledgeNode, Project
from app.db.session import SessionLocal
from tests.helpers import make_project, pm_headers


def _project(name: str = "Graph models") -> int:
    return make_project(pm_headers(), name=name)["id"]


def _node(project_id: int, *, node_type: str = "task", entity_table: str = "tasks",
          entity_id: int = 1, label: str = "Task one", canonical_key: str | None = None) -> KnowledgeNode:
    return KnowledgeNode(
        project_id=project_id,
        node_type=node_type,
        entity_table=entity_table,
        entity_id=entity_id,
        label=label,
        canonical_key=canonical_key or f"{entity_table}:{entity_id}",
    )


def _edge(project_id: int, source_id: int, target_id: int, relation_type: str = "DEPENDS_ON") -> KnowledgeEdge:
    return KnowledgeEdge(
        project_id=project_id,
        source_node_id=source_id,
        target_node_id=target_id,
        relation_type=relation_type,
        extraction_method="deterministic",
        created_by="test",
    )


def test_node_uniqueness_is_scoped_to_project_type_and_key():
    pid = _project()
    with SessionLocal() as db:
        db.add(_node(pid))
        db.commit()
        db.add(_node(pid, label="Duplicate label"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_the_same_canonical_key_is_allowed_in_another_project():
    first = _project("Graph A")
    second = _project("Graph B")
    with SessionLocal() as db:
        db.add_all([_node(first), _node(second)])
        db.commit()
        assert db.scalar(select(KnowledgeNode.id).where(KnowledgeNode.project_id == first))
        assert db.scalar(select(KnowledgeNode.id).where(KnowledgeNode.project_id == second))


def test_an_edge_cannot_point_at_itself():
    pid = _project()
    with SessionLocal() as db:
        node = _node(pid)
        db.add(node)
        db.flush()
        db.add(_edge(pid, node.id, node.id, relation_type="RELATED_TO"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_edge_uniqueness_prevents_duplicate_retries():
    pid = _project()
    with SessionLocal() as db:
        source = _node(pid, entity_id=1)
        target = _node(pid, entity_id=2)
        db.add_all([source, target])
        db.flush()
        db.add(_edge(pid, source.id, target.id))
        db.commit()
        db.add(_edge(pid, source.id, target.id))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_defaults_mark_edges_verified_and_metadata_empty():
    pid = _project()
    with SessionLocal() as db:
        source = _node(pid, entity_id=1)
        target = _node(pid, entity_id=2)
        db.add_all([source, target])
        db.flush()
        db.add(_edge(pid, source.id, target.id, relation_type="HAS_STORY"))
        db.commit()
        edge = db.scalar(select(KnowledgeEdge))
        assert edge.verification_status == "verified" and edge.confidence == 1.0
        node = db.scalar(select(KnowledgeNode).where(KnowledgeNode.id == source.id))
        assert node.node_metadata == {}


def test_deleting_a_project_removes_its_graph():
    pid = _project()
    with SessionLocal() as db:
        source = _node(pid, entity_id=1)
        target = _node(pid, entity_id=2)
        db.add_all([source, target])
        db.flush()
        db.add(_edge(pid, source.id, target.id))
        db.add(KnowledgeExtractionRun(project_id=pid, trigger="manual"))
        db.commit()

        db.execute(delete(Project).where(Project.id == pid))
        db.commit()

        assert db.scalar(select(KnowledgeNode.id)) is None
        assert db.scalar(select(KnowledgeEdge.id)) is None
        assert db.scalar(select(KnowledgeExtractionRun.id)) is None

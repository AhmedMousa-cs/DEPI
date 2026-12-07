"""Phase 7: the traversal uses the declared indexes at realistic project scale.

The graph is one project's data, so ~500 nodes/edges is a deliberately large project. The test
does not assert wall-clock time (CI machines vary); it asserts the planner does not fall back to a
sequential scan of ``knowledge_edges`` and that the recursive result stays bounded.
"""
from __future__ import annotations

import json

from sqlalchemy import text

from app.db.models import KnowledgeEdge, KnowledgeNode
from app.db.session import SessionLocal
from app.services.knowledge_graph_query import TRAVERSAL_SQL, subgraph_around
from helpers import make_project, pm_headers

PROJECT_SCALE = 500


def test_declared_indexes_exist(db_session):
    rows = dict(
        db_session.execute(
            text("SELECT indexname, indexdef FROM pg_indexes WHERE tablename IN ('knowledge_nodes', 'knowledge_edges')")
        ).all()
    )
    assert rows["ix_knowledge_nodes_entity"]
    assert rows["ix_knowledge_nodes_project_type"]
    for name in ("ix_knowledge_edges_source", "ix_knowledge_edges_target",
                 "ix_knowledge_edges_project_relation", "ix_knowledge_edges_candidate"):
        assert name in rows, name


def test_recursive_traversal_avoids_a_sequential_scan_at_project_scale(db_session):
    pid = make_project(pm_headers(), name="Graph scale")["id"]
    with SessionLocal() as db:
        nodes = [
            KnowledgeNode(project_id=pid, node_type="task", entity_table="tasks", entity_id=i,
                          label=f"Task {i}", canonical_key=f"tasks:{i}", node_metadata={})
            for i in range(PROJECT_SCALE)
        ]
        db.add_all(nodes)
        db.flush()
        edges = [
            KnowledgeEdge(project_id=pid, source_node_id=nodes[i].id,
                          target_node_id=nodes[i + 1].id,
                          relation_type="DEPENDS_ON", created_by="test")
            for i in range(PROJECT_SCALE - 1)
        ]
        db.add_all(edges)
        db.commit()
        start_id = nodes[0].id

    params = {"start_id": start_id, "project_id": pid, "depth": 3, "limit": 201}
    plan = db_session.execute(
        text("EXPLAIN (ANALYZE, FORMAT JSON) " + str(TRAVERSAL_SQL)), params
    ).scalar()
    plan_text = json.dumps(plan)
    assert "Seq Scan on knowledge_edges" not in plan_text, plan_text
    assert "Index Scan" in plan_text or "Bitmap Index Scan" in plan_text

    result = subgraph_around(db_session, project_id=pid, start_node_id=start_id, depth=3)
    assert len(result.nodes) == 4  # start + 3 hops on a one-way chain
    assert result.truncated is False

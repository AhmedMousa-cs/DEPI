"""Phase 5: knowledge-graph API — auth, project isolation, review and rebuild audit."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import (
    Job,
    KnowledgeEdge,
    KnowledgeNode,
    Project,
    Requirement,
    Risk,
    Source,
    Task,
    TaskDependency,
    TeamMember,
    User,
    UserStory,
)
from app.db.session import SessionLocal
from app.services.knowledge_graph_builder import build_deterministic_graph
from helpers import assign_tl, audit_rows, client, make_project, pm_headers, tl_headers

_BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _project(name="Knowledge graph API"):
    return make_project(pm_headers(), name=name)["id"]


def _seed(pid: int, *, label: str = "Login module") -> dict:
    with SessionLocal() as db:
        source = Source(project_id=pid, kind="note", title="Seed note", phase="initial",
                        content_text="Login module text", created_at=_BASE)
        db.add(source)
        db.flush()
        req = Requirement(project_id=pid, type="functional", text=label, source_id=source.id,
                          status="approved", confidence=1.0)
        db.add(req)
        db.flush()
        story = UserStory(project_id=pid, requirement_id=req.id, text=f"User needs {label}",
                          review_status="approved", confidence=1.0)
        db.add(story)
        db.flush()
        member = TeamMember(project_id=pid, name="Alice")
        db.add(member)
        db.flush()
        t1 = Task(project_id=pid, story_id=story.id, title="Build login form",
                  review_status="approved", assignee_member_id=member.id, estimate_hours=8)
        t2 = Task(project_id=pid, story_id=story.id, title="Test login flow",
                  review_status="approved", estimate_hours=4)
        db.add_all([t1, t2])
        db.flush()
        db.add(TaskDependency(task_id=t2.id, depends_on_task_id=t1.id))
        risk = Risk(project_id=pid, title="Auth delay", description="Auth delay description",
                    severity="high", likelihood="medium", status="open",
                    evidence_refs=[{"type": "task", "id": str(t1.id)}], created_by="test")
        db.add(risk)
        db.commit()
        ids = {"source": source.id, "req": req.id, "story": story.id, "task": t1.id,
               "task2": t2.id, "risk": risk.id}
    with SessionLocal() as db:
        build_deterministic_graph(db, pid)
        db.commit()
    return ids


def _node_id(pid: int, entity_table: str, entity_id: int) -> int:
    with SessionLocal() as db:
        return db.scalar(select(KnowledgeNode.id).where(
            KnowledgeNode.project_id == pid,
            KnowledgeNode.entity_table == entity_table,
            KnowledgeNode.entity_id == entity_id,
        ))


def _pm_id() -> int:
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == "pm@nexus.test"))


def _add_candidate(pid: int, source_id: int) -> int:
    from app.services.knowledge_graph_builder import upsert_edge, upsert_node

    with SessionLocal() as db:
        concept, _ = upsert_node(
            db, project_id=pid, node_type="concept", label="Authentication module",
            canonical_key="authentication-module",
            metadata={"source_id": source_id, "quote_verified": True},
        )
        source_node = db.scalar(select(KnowledgeNode).where(
            KnowledgeNode.project_id == pid, KnowledgeNode.entity_table == "sources",
            KnowledgeNode.entity_id == source_id,
        ))
        upsert_edge(
            db, project_id=pid, source=concept, target=source_node, relation_type="RELATED_TO",
            reason="LLM concept from seed note", extraction_method="llm", confidence=0.7,
            verification_status="candidate", created_by="agent:graph_extraction",
            evidence_source_id=source_id, evidence_text="Login module text",
        )
        db.commit()
        return db.scalar(select(KnowledgeEdge.id).where(
            KnowledgeEdge.project_id == pid,
            KnowledgeEdge.verification_status == "candidate",
        ))


def test_overview_lists_counts_and_requires_access():
    pm = pm_headers()
    pid = _project()
    ids = _seed(pid)
    assign_tl(pid)

    r = client.get(f"/projects/{pid}/knowledge-graph/overview", headers=pm)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_nodes"] >= 6 and body["total_edges"] >= 5
    assert body["nodes_by_type"]["task"] == 2
    assert body["edges_by_type"]["DEPENDS_ON"] == 1

    assert client.get(f"/projects/{pid}/knowledge-graph/overview", headers=tl_headers()).status_code == 200
    r = client.get(f"/projects/{pid}/knowledge-graph/overview", headers={})
    assert r.status_code == 401


def test_nodes_are_searchable_paginated_and_404_on_a_foreign_node():
    pm = pm_headers()
    pid = _project()
    ids = _seed(pid)

    r = client.get(f"/projects/{pid}/knowledge-graph/nodes", params={"q": "login", "limit": 2},
                   headers=pm)
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) == 2 and body["truncated"] is True
    assert all("login" in item["label"].lower() for item in body["items"])

    r = client.get(f"/projects/{pid}/knowledge-graph/nodes", params={"node_type": "nonsense"},
                   headers=pm)
    assert r.status_code == 422

    node_id = _node_id(pid, "tasks", ids["task"])
    assert client.get(f"/projects/{pid}/knowledge-graph/nodes/{node_id}", headers=pm).status_code == 200

    other_pid = _project("Other graph")
    other_ids = _seed(other_pid, label="Login module")
    foreign_id = _node_id(other_pid, "tasks", other_ids["task"])
    assert client.get(f"/projects/{pid}/knowledge-graph/nodes/{foreign_id}", headers=pm).status_code == 404
    assert client.get(f"/projects/{pid}/knowledge-graph/nodes/{foreign_id}/subgraph",
                      headers=pm).status_code == 404


def test_node_detail_and_subgraph_expose_only_local_neighbours():
    pm = pm_headers()
    pid = _project()
    ids = _seed(pid)
    node_id = _node_id(pid, "tasks", ids["task"])

    detail = client.get(f"/projects/{pid}/knowledge-graph/nodes/{node_id}", headers=pm).json()
    assert detail["node"]["entity_id"] == ids["task"]
    assert {row["relation_type"] for row in detail["edges_out"] + detail["edges_in"]} >= {
        "CONTAINS_TASK", "DEPENDS_ON", "ASSIGNED_TO", "INDICATES_RISK"
    }
    assert all(item["project_id"] == pid for item in detail["neighbors"])

    sub = client.get(f"/projects/{pid}/knowledge-graph/nodes/{node_id}/subgraph",
                     params={"depth": 99}, headers=pm)
    assert sub.status_code == 200, sub.text
    assert all(node["project_id"] == pid for node in sub.json()["nodes"])
    assert len(sub.json()["nodes"]) <= 200


def test_graph_query_is_grounded_cited_and_project_scoped():
    pm = pm_headers()
    pid = _project()
    ids = _seed(pid)
    other_pid = _project("Other graph")
    _seed(other_pid, label="Login module")

    r = client.post(f"/projects/{pid}/knowledge-graph/query",
                    json={"question": "what depends on the login module?"}, headers=pm)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["citations"] and body["reasoning_path"]
    assert body["confidence"] == "high"
    assert all(node["project_id"] == pid for node in body["entities"])

    empty = client.post(f"/projects/{pid}/knowledge-graph/query",
                        json={"question": "quantum banana"}, headers=pm)
    assert empty.status_code == 200 and empty.json()["entities"] == []

    assert client.post(f"/projects/{pid}/knowledge-graph/query", json={"question": ""},
                       headers=pm).status_code == 422


def test_query_text_cannot_inject_sql():
    pm = pm_headers()
    pid = _project()
    _seed(pid)
    payload = "'; DROP TABLE knowledge_nodes; --"
    r = client.post(f"/projects/{pid}/knowledge-graph/query", json={"question": payload}, headers=pm)
    assert r.status_code == 200, r.text
    assert client.get(f"/projects/{pid}/knowledge-graph/overview", headers=pm).status_code == 200


def test_candidates_are_pm_only_and_review_is_audited():
    pm = pm_headers()
    pid = _project()
    ids = _seed(pid)
    assign_tl(pid)
    edge_id = _add_candidate(pid, ids["source"])

    assert client.get(f"/projects/{pid}/knowledge-graph/candidates",
                      headers=tl_headers()).status_code == 403
    r = client.get(f"/projects/{pid}/knowledge-graph/candidates", headers=pm)
    assert r.status_code == 200, r.text
    rows = r.json()
    assert [row["id"] for row in rows] == [edge_id]
    assert rows[0]["verification_status"] == "candidate"
    assert rows[0]["source_label"] == "Authentication module"

    r = client.post(f"/projects/{pid}/knowledge-graph/edges/{edge_id}/verify",
                    json={"decision": "verified"}, headers=pm)
    assert r.status_code == 200, r.text
    assert r.json()["verification_status"] == "verified"
    assert r.json()["reviewed_by"] == _pm_id()
    assert len(audit_rows("knowledge_graph.edge_reviewed")) == 1

    # A verified edge is no longer a candidate, and an unknown edge id is a 404.
    assert client.get(f"/projects/{pid}/knowledge-graph/candidates", headers=pm).json() == []
    other_pid = _project("Other graph")
    _seed(other_pid)
    assert client.post(f"/projects/{pid}/knowledge-graph/edges/{edge_id + 999}/verify",
                       json={"decision": "rejected"}, headers=pm).status_code == 404


def test_rebuild_is_pm_only_idempotent_and_audited():
    pm = pm_headers()
    pid = _project()
    _seed(pid)
    assign_tl(pid)

    assert client.post(f"/projects/{pid}/knowledge-graph/rebuild",
                       headers=tl_headers()).status_code == 403

    first = client.post(f"/projects/{pid}/knowledge-graph/rebuild", headers=pm)
    assert first.status_code == 202, first.text
    body = first.json()
    assert body["type"] == "knowledge_graph.rebuild"
    assert body["status"] in ("queued", "running")

    second = client.post(f"/projects/{pid}/knowledge-graph/rebuild", headers=pm)
    assert second.status_code == 202 and second.json()["id"] == body["id"]
    with SessionLocal() as db:
        assert len(list(db.scalars(select(Job).where(Job.project_id == pid,
                                                     Job.type == "knowledge_graph.rebuild")))) == 1
    audits = audit_rows("knowledge_graph.rebuild_triggered")
    assert len(audits) == 1 and audits[0].after["job_id"] == body["id"]

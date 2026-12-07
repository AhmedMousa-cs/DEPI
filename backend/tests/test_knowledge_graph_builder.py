"""Phase 2: deterministic graph builder — idempotency, filtering, cascade and LLM candidate safety."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, select

from app.agents.graph_extraction import ExtractedConcept, GraphExtractionOutput, save_candidate_edges
from app.db.models import (
    ChangeRequest,
    Decision,
    ExecutionEvent,
    KnowledgeEdge,
    KnowledgeNode,
    PlanVersion,
    Project,
    ProjectMilestone,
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
from tests.helpers import make_project, pm_headers

_BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _project(name: str = "Graph builder") -> int:
    return make_project(pm_headers(), name=name)["id"]


def _pm_id() -> int:
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == "pm@nexus.test"))


def _seed_graph(pid: int, *, approved: bool = True) -> dict:
    """Create a minimal project graph: req, story, task(s), dep, risk, event, change, decision."""
    with SessionLocal() as db:
        s = Source(project_id=pid, kind="note", title="Seed", phase="initial",
                   content_text="Seed text", created_at=_BASE)
        db.add(s)
        db.flush()
        req = Requirement(project_id=pid, type="functional", text="Login module",
                          source_id=s.id, status="approved", confidence=1.0)
        db.add(req)
        db.flush()
        story = UserStory(project_id=pid, requirement_id=req.id, text="User logs in",
                          review_status="approved", confidence=1.0)
        db.add(story)
        db.flush()
        member = TeamMember(project_id=pid, name="Alice")
        db.add(member)
        db.flush()
        rs = "approved" if approved else "draft"
        t1 = Task(project_id=pid, story_id=story.id, title="Build login form",
                  review_status=rs, assignee_member_id=member.id, estimate_hours=8)
        db.add(t1)
        db.flush()
        t2 = Task(project_id=pid, story_id=story.id, title="Test login flow",
                  review_status=rs, estimate_hours=4)
        db.add(t2)
        db.flush()
        db.add(TaskDependency(task_id=t2.id, depends_on_task_id=t1.id))
        risk = Risk(project_id=pid, plan_version_id=None, title="Auth delay",
                    description="Auth delay description",
                    severity="high", likelihood="medium", status="open",
                    evidence_refs=[{"type": "task", "id": str(t1.id)}], created_by="test")
        db.add(risk)
        db.flush()
        pm = _pm_id()
        event = ExecutionEvent(project_id=pid, raw_text="Auth API is slow",
                               summary="Auth API slow", category="blocker",
                               event_type="blocker", severity="high", confidence=1.0,
                               target_task_id=t1.id, created_by="test", created_at=_BASE)
        db.add(event)
        db.flush()
        change = ChangeRequest(project_id=pid, target_task_id=t1.id, payload={},
                               reason="Extend timeline", status="draft", created_by="test")
        db.add(change)
        db.flush()
        decision = Decision(project_id=pid, subject_type="task", subject_id=t1.id,
                            decision="approved", title="Login approach approved",
                            decided_by=pm, decided_at=_BASE)
        db.add(decision)
        db.flush()
        plan_v = PlanVersion(project_id=pid, version=1, snapshot={"tasks": [], "capacity": {}},
                             created_by="test")
        db.add(plan_v)
        db.commit()
        return {
            "source": s.id, "req": req.id, "story": story.id, "member": member.id,
            "tasks": [t1.id, t2.id], "risk": risk.id, "event": event.id,
            "change": change.id, "decision": decision.id, "plan_version": plan_v.id,
        }


def _build(pid: int) -> tuple[int, int]:
    with SessionLocal() as db:
        r = build_deterministic_graph(db, pid)
        db.commit()
        return r.nodes_created, r.edges_created


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_build_twice_produces_same_counts():
    pid = _project()
    _seed_graph(pid)
    n1, e1 = _build(pid)
    n2, e2 = _build(pid)
    assert n1 > 0 and e1 > 0
    assert n2 == 0 and e2 == 0  # idempotent: second run adds nothing


def test_rejected_requirement_does_not_produce_a_node():
    pid = _project()
    _seed_graph(pid)
    with SessionLocal() as db:
        req = db.scalar(select(Requirement).where(Requirement.project_id == pid))
        req.status = "rejected"
        db.commit()
    _build(pid)
    with SessionLocal() as db:
        assert db.scalar(
            select(KnowledgeNode.id).where(
                KnowledgeNode.project_id == pid,
                KnowledgeNode.entity_table == "requirements",
            )
        ) is None


def test_task_dependency_edge_goes_in_correct_direction():
    pid = _project()
    data = _seed_graph(pid)
    _build(pid)
    with SessionLocal() as db:
        t1 = db.scalar(
            select(KnowledgeNode).where(
                KnowledgeNode.project_id == pid,
                KnowledgeNode.entity_table == "tasks",
                KnowledgeNode.entity_id == data["tasks"][0],
            )
        )
        t2 = db.scalar(
            select(KnowledgeNode).where(
                KnowledgeNode.project_id == pid,
                KnowledgeNode.entity_table == "tasks",
                KnowledgeNode.entity_id == data["tasks"][1],
            )
        )
        # t2 depends on t1
        edge = db.scalar(
            select(KnowledgeEdge).where(
                KnowledgeEdge.source_node_id == t2.id,
                KnowledgeEdge.target_node_id == t1.id,
                KnowledgeEdge.relation_type == "DEPENDS_ON",
            )
        )
        assert edge is not None, "DEPENDS_ON edge must exist t2 -> t1"
        assert edge.verification_status == "verified"
        assert edge.extraction_method == "deterministic"


def test_risk_evidence_refs_skip_missing_tasks():
    pid = _project()
    data = _seed_graph(pid)
    with SessionLocal() as db:
        risk = db.get(Risk, data["risk"])
        risk.evidence_refs = [{"type": "task", "id": "99999"}]
        db.commit()
    _build(pid)
    with SessionLocal() as db:
        edges = list(
            db.scalars(
                select(KnowledgeEdge).where(
                    KnowledgeEdge.project_id == pid,
                    KnowledgeEdge.relation_type == "INDICATES_RISK",
                )
            )
        )
        assert len(edges) == 0, "no INDICATES_RISK edge for non-existent task"


def test_draft_task_skipped_not_in_graph():
    pid = _project()
    _seed_graph(pid, approved=False)
    _build(pid)
    with SessionLocal() as db:
        task_nodes = list(
            db.scalars(
                select(KnowledgeNode).where(
                    KnowledgeNode.project_id == pid,
                    KnowledgeNode.entity_table == "tasks",
                )
            )
        )
        assert len(task_nodes) == 0, "draft tasks must not appear as nodes"


def test_cascade_deletes_with_project():
    pid = _project()
    _seed_graph(pid)
    _build(pid)
    with SessionLocal() as db:
        db.execute(delete(Project).where(Project.id == pid))
        db.commit()
        assert db.scalar(select(KnowledgeNode.id).where(KnowledgeNode.project_id == pid)) is None
        assert db.scalar(select(KnowledgeEdge.id).where(KnowledgeEdge.project_id == pid)) is None


def test_llm_candidate_edge_with_failed_quote_is_candidate():
    pid = _project()
    data = _seed_graph(pid)
    _build(pid)
    concept = ExtractedConcept(
        label="SSL Certificate",
        related_to_entity_table="tasks",
        related_to_entity_id=data["tasks"][0],
        relation_type="RELATED_TO",
        exact_quote="This sentence does NOT appear in the source text",
        confidence=0.9,
    )
    output = GraphExtractionOutput(concepts=[concept])
    with SessionLocal() as db:
        source = db.scalar(select(Source).where(Source.project_id == pid))
        result = save_candidate_edges(
            db, project_id=pid, source_id=source.id, source_text=source.content_text,
            output=output,
        )
        db.commit()
        edge = db.scalar(
            select(KnowledgeEdge).where(
                KnowledgeEdge.project_id == pid,
                KnowledgeEdge.extraction_method == "llm",
            )
        )
        assert edge is not None, "an LLM edge must exist"
        assert edge.verification_status == "candidate", "unverified quote -> candidate status"
        assert edge.confidence <= 0.3, "confidence must be capped for unverified quote"
        node = db.get(KnowledgeNode, edge.source_node_id)
        assert node.node_metadata["quote_verified"] is False



def test_llm_concept_without_entity_id_links_to_source_as_candidate():
    pid = _project()
    _seed_graph(pid)
    _build(pid)
    concept = ExtractedConcept(
        label="SSO Gateway",
        related_to_entity_table=None,
        related_to_entity_id=None,
        relation_type="RELATED_TO",
        exact_quote="This sentence does NOT appear in the source text",
        confidence=0.85,
    )
    output = GraphExtractionOutput(concepts=[concept])
    with SessionLocal() as db:
        source = db.scalar(select(Source).where(Source.project_id == pid))
        result = save_candidate_edges(
            db, project_id=pid, source_id=source.id, source_text=source.content_text,
            output=output,
        )
        db.commit()
        assert result.nodes_created == 1
        assert result.edges_created == 1
        edge = db.scalar(
            select(KnowledgeEdge).where(
                KnowledgeEdge.project_id == pid,
                KnowledgeEdge.extraction_method == "llm",
            )
        )
        assert edge is not None
        assert edge.verification_status == "candidate"
        assert edge.relation_type == "RELATED_TO"
        target_node = db.get(KnowledgeNode, edge.target_node_id)
        assert target_node.entity_table == "sources"
        assert target_node.entity_id == source.id

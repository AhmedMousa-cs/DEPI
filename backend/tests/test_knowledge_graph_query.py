"""Phase 3: project-scoped knowledge graph reads — traversal bounds, search and overview."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select

from app.db.models import (
    Decision,
    ExecutionEvent,
    KnowledgeEdge,
    KnowledgeExtractionRun,
    KnowledgeNode,
    PlanVersion,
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
from app.services.knowledge_graph_query import (
    MAX_DEPTH,
    direct_relationships,
    overview,
    search_nodes,
    subgraph_around,
)
from helpers import make_project, pm_headers

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _project(name: str) -> int:
    return make_project(pm_headers(), name=name)["id"]


def _pm_id() -> int:
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == "pm@nexus.test"))


def _seed_chain(pid: int, *, prefix: str = "Login", tasks: int = 4) -> dict:
    """A source -> requirement -> story -> tasks chain, plus member/risk/event/decision/plan."""
    with SessionLocal() as db:
        source = Source(
            project_id=pid, kind="note", title=f"{prefix} brief", phase="initial",
            content_text=f"{prefix} integration is needed for the portal", created_at=BASE,
        )
        db.add(source)
        db.flush()
        requirement = Requirement(
            project_id=pid, type="functional", text=f"{prefix} must work",
            source_id=source.id, status="approved", confidence=1.0,
        )
        db.add(requirement)
        db.flush()
        story = UserStory(
            project_id=pid, requirement_id=requirement.id, text=f"{prefix} story",
            review_status="approved", confidence=1.0,
        )
        db.add(story)
        db.flush()
        member = TeamMember(project_id=pid, name=f"{prefix} owner")
        db.add(member)
        db.flush()
        rows = []
        for index in range(tasks):
            task = Task(
                project_id=pid, story_id=story.id, title=f"{prefix} task {index + 1}",
                review_status="approved", assignee_member_id=member.id if index == 0 else None,
                estimate_hours=4,
            )
            db.add(task)
            db.flush()
            rows.append(task)
            if index > 0:
                db.add(TaskDependency(task_id=task.id, depends_on_task_id=rows[index - 1].id))
        risk = Risk(
            project_id=pid, plan_version_id=None, title=f"{prefix} delay risk",
            description=f"{prefix} may be delayed", severity="high", likelihood="medium",
            status="open", evidence_refs=[{"type": "task", "id": str(rows[0].id)}],
            created_by="test",
        )
        db.add(risk)
        db.flush()
        event = ExecutionEvent(
            project_id=pid, raw_text=f"{prefix} gateway is slow", summary=f"{prefix} slowdown",
            category="blocker", event_type="blocker", severity="high", confidence=1.0,
            target_task_id=rows[0].id, created_by="test", created_at=BASE,
        )
        db.add(event)
        db.flush()
        db.add(Decision(
            project_id=pid, subject_type="task", subject_id=rows[0].id, decision="approved",
            title=f"{prefix} approach", decided_by=_pm_id(), decided_at=BASE,
        ))
        db.add(PlanVersion(
            project_id=pid, version=1, snapshot={"tasks": [], "capacity": {}}, created_by="test",
        ))
        db.commit()
        return {
            "source": source.id, "requirement": requirement.id, "story": story.id,
            "member": member.id, "tasks": [task.id for task in rows], "risk": risk.id,
            "event": event.id,
        }


def _build(pid: int) -> None:
    with SessionLocal() as db:
        build_deterministic_graph(db, pid)
        db.commit()


def _seed_plain_chain(pid: int, *, tasks: int = 4) -> list[int]:
    """A dependency chain whose tasks have separate stories (no shared hub).

    The regular seed makes every task a child of one story, so two hops reach the whole plan.
    This helper keeps hop distance meaningful for traversal-depth assertions.
    """
    with SessionLocal() as db:
        source = Source(project_id=pid, kind="note", title="Chain", phase="initial",
                        content_text="A plain dependency chain", created_at=BASE)
        db.add(source)
        db.flush()
        created: list[Task] = []
        for index in range(tasks):
            requirement = Requirement(
                project_id=pid, type="functional", text=f"Chain requirement {index + 1}",
                source_id=source.id, status="approved", confidence=1.0,
            )
            db.add(requirement)
            db.flush()
            story = UserStory(
                project_id=pid, requirement_id=requirement.id,
                text=f"Chain story {index + 1}", review_status="approved", confidence=1.0,
            )
            db.add(story)
            db.flush()
            task = Task(
                project_id=pid, story_id=story.id, title=f"Chain task {index + 1}",
                review_status="approved", estimate_hours=4,
            )
            db.add(task)
            db.flush()
            created.append(task)
            if index > 0:
                db.add(TaskDependency(task_id=task.id, depends_on_task_id=created[index - 1].id))
        db.commit()
        return [task.id for task in created]


def _node(pid: int, entity_table: str, entity_id: int) -> KnowledgeNode:
    with SessionLocal() as db:
        node = db.scalar(
            select(KnowledgeNode).where(
                KnowledgeNode.project_id == pid,
                KnowledgeNode.entity_table == entity_table,
                KnowledgeNode.entity_id == entity_id,
            )
        )
        assert node is not None
        return node


def test_subgraph_follows_dependencies_within_depth_and_clamps():
    pid = _project("Query depth")
    task_rows = _seed_plain_chain(pid, tasks=4)
    _build(pid)
    start = _node(pid, "tasks", task_rows[0]).id

    with SessionLocal() as db:
        one = subgraph_around(db, project_id=pid, start_node_id=start, depth=1)
        two = subgraph_around(db, project_id=pid, start_node_id=start, depth=2)
        deep = subgraph_around(db, project_id=pid, start_node_id=start, depth=99)
        zero = subgraph_around(db, project_id=pid, start_node_id=start, depth=0)

    def task_ids(subgraph):
        return {node.entity_id for node in subgraph.nodes if node.entity_table == "tasks"}

    assert {task_rows[0], task_rows[1]} <= task_ids(one)
    assert task_rows[2] not in task_ids(one)
    assert {task_rows[0], task_rows[1], task_rows[2]} <= task_ids(two)
    assert task_rows[3] not in task_ids(two)
    assert task_rows[3] in task_ids(deep)
    assert task_ids(zero) == {task_rows[0], task_rows[1]}  # depth is clamped to at least 1
    assert MAX_DEPTH == 3


def test_subgraph_never_crosses_projects_even_with_a_corrupt_edge():
    first = _project("Query isolation A")
    second = _project("Query isolation B")
    a = _seed_chain(first, prefix="Alpha")
    b = _seed_chain(second, prefix="Beta")
    _build(first)
    _build(second)
    a_node = _node(first, "tasks", a["tasks"][0])
    b_node = _node(second, "tasks", b["tasks"][0])

    with SessionLocal() as db:
        # Simulate a corrupt edge row: project A, but the target node belongs to B.
        db.add(KnowledgeEdge(
            project_id=first, source_node_id=a_node.id, target_node_id=b_node.id,
            relation_type="RELATED_TO", extraction_method="deterministic",
            confidence=1.0, verification_status="verified", created_by="test",
        ))
        db.commit()
        subgraph = subgraph_around(db, project_id=first, start_node_id=a_node.id, depth=3)

    assert subgraph.nodes, "the valid project-A neighbourhood must still be returned"
    assert all(node.project_id == first for node in subgraph.nodes)
    assert b_node.id not in {node.id for node in subgraph.nodes}
    assert all(edge.project_id == first for edge in subgraph.edges)


def test_subgraph_rejects_a_start_node_from_another_project():
    first = _project("Query start A")
    second = _project("Query start B")
    _seed_chain(first, prefix="Alpha")
    b = _seed_chain(second, prefix="Beta")
    _build(first)
    _build(second)
    foreign = _node(second, "tasks", b["tasks"][0]).id
    with SessionLocal() as db:
        result = subgraph_around(db, project_id=first, start_node_id=foreign, depth=2)
    assert result.nodes == [] and result.edges == [] and result.truncated is False


def test_direct_relationships_returns_both_directions_and_is_project_scoped():
    pid = _project("Query neighbours")
    data = _seed_chain(pid)
    _build(pid)
    with SessionLocal() as db:
        result = direct_relationships(db, project_id=pid, entity_table="tasks",
                                      entity_id=data["tasks"][0])
        assert "error" not in result
        assert result["node"]["entity_table"] == "tasks"
        assert any(edge["relation_type"] == "CONTAINS_TASK" for edge in result["edges_in"])
        assert any(edge["relation_type"] == "ASSIGNED_TO" for edge in result["edges_out"])
        # Every edge endpoint has a label, so a caller never has to resolve a bare node id.
        endpoints = {
            edge["target_node_id"] for edge in result["edges_out"]
        } | {edge["source_node_id"] for edge in result["edges_in"]}
        labels = {row["id"]: row["label"] for row in result["neighbors"]}
        assert endpoints <= set(labels)
        assert all(label for label in labels.values())

        unknown = direct_relationships(db, project_id=pid, entity_table="tasks", entity_id=999999)
        assert "error" in unknown


def test_direct_relationships_cannot_read_another_projects_entity():
    first = _project("Query direct A")
    second = _project("Query direct B")
    _seed_chain(first, prefix="Alpha")
    b = _seed_chain(second, prefix="Beta")
    _build(first)
    _build(second)
    with SessionLocal() as db:
        result = direct_relationships(db, project_id=first, entity_table="tasks",
                                      entity_id=b["tasks"][0])
    assert "error" in result


def test_direct_relationships_hides_a_corrupt_cross_project_edge():
    first = _project("Query direct corrupt A")
    second = _project("Query direct corrupt B")
    a = _seed_chain(first, prefix="Alpha")
    b = _seed_chain(second, prefix="Beta")
    _build(first)
    _build(second)
    a_node = _node(first, "tasks", a["tasks"][0])
    b_node = _node(second, "tasks", b["tasks"][0])
    with SessionLocal() as db:
        corrupt = KnowledgeEdge(
            project_id=first, source_node_id=a_node.id, target_node_id=b_node.id,
            relation_type="RELATED_TO", extraction_method="deterministic",
            confidence=1.0, verification_status="verified", created_by="test",
        )
        db.add(corrupt)
        db.commit()
        corrupt_id = corrupt.id
        result = direct_relationships(db, project_id=first, entity_table="tasks",
                                      entity_id=a["tasks"][0])

    assert "error" not in result
    edge_ids = {row["id"] for row in result["edges_out"] + result["edges_in"]}
    assert corrupt_id not in edge_ids
    assert b_node.id not in {row["source_node_id"] for row in result["edges_out"]}
    assert b_node.id not in {row["target_node_id"] for row in result["edges_out"]}


def test_search_nodes_ranks_label_hits_and_supports_type_aliases():
    pid = _project("Query search")
    _seed_chain(pid)
    _build(pid)
    with SessionLocal() as db:
        hits = search_nodes(db, project_id=pid, query="login")
        labels = [node.label for node in hits]
        assert any("Login" in label for label in labels)
        assert all(node.project_id == pid for node in hits)

        risks = search_nodes(db, project_id=pid, query="risks")
        assert risks and all(node.node_type == "risk" for node in risks)

        filtered = search_nodes(db, project_id=pid, query="login", node_type="task")
        assert filtered and all(node.node_type == "task" for node in filtered)

        assert len(search_nodes(db, project_id=pid, query="login", limit=1)) == 1
        assert search_nodes(db, project_id=pid, query="no-such-term-anywhere") == []
        assert search_nodes(db, project_id=pid, query="%") == []  # wildcards are literal


def test_search_nodes_never_returns_another_projects_nodes():
    first = _project("Query search A")
    second = _project("Query search B")
    _seed_chain(first, prefix="Shared")
    _seed_chain(second, prefix="Shared")
    _build(first)
    _build(second)
    with SessionLocal() as db:
        first_ids = {node.id for node in search_nodes(db, project_id=first, query="shared")}
        second_ids = {node.id for node in search_nodes(db, project_id=second, query="shared")}
    assert first_ids and second_ids
    assert first_ids.isdisjoint(second_ids)


def test_overview_counts_are_project_scoped_and_report_the_last_rebuild():
    first = _project("Query overview A")
    second = _project("Query overview B")
    _seed_chain(first, prefix="Alpha")
    _seed_chain(second, prefix="Beta")
    _build(first)
    _build(second)

    with SessionLocal() as db:
        first_overview = overview(db, project_id=first)
        assert first_overview["total_nodes"] > 0
        assert first_overview["total_edges"] > 0
        assert first_overview["last_rebuilt_at"] is None

        db.add(KnowledgeExtractionRun(
            project_id=first, trigger="manual", status="done", nodes_created=1,
            edges_created=1, finished_at=BASE,
        ))
        db.commit()
        refreshed = overview(db, project_id=first)
        assert refreshed["last_rebuilt_at"] == BASE.isoformat()

        # counts never include the other project's rows
        node_count = db.scalar(
            select(func.count()).select_from(KnowledgeNode).where(KnowledgeNode.project_id == first)
        )
        assert refreshed["total_nodes"] == node_count
        other = overview(db, project_id=second)
        other_count = db.scalar(
            select(func.count()).select_from(KnowledgeNode).where(KnowledgeNode.project_id == second)
        )
        assert other["total_nodes"] == other_count
        assert other["last_rebuilt_at"] is None

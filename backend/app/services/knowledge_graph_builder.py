"""Deterministic graph construction from existing relational data.

No LLM call in this module: every node and edge here is derived from a real FK or a stored
JSON evidence reference, so it defaults to ``verification_status="verified"``. LLM-extracted
concepts live in ``app/agents/graph_extraction.py`` and are always ``candidate``.

Every function takes an explicit ``project_id`` and filters on it. Re-running is idempotent:
nodes are matched on (project_id, node_type, canonical_key) and edges on
(source_node_id, target_node_id, relation_type).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    ChangeRequest,
    Decision,
    ExecutionEvent,
    KnowledgeEdge,
    KnowledgeNode,
    PlanVersion,
    ProjectMilestone,
    Requirement,
    Risk,
    Source,
    Task,
    TaskDependency,
    TeamMember,
    UserStory,
)

CREATED_BY = "system:graph_builder"

# decisions.subject_type is polymorphic; map it to (node_type, entity_table).
DECISION_SUBJECTS: dict[str, tuple[str, str]] = {
    "requirement": ("requirement", "requirements"),
    "requirements": ("requirement", "requirements"),
    "story": ("story", "user_stories"),
    "user_story": ("story", "user_stories"),
    "task": ("task", "tasks"),
    "plan_version": ("plan_version", "plan_versions"),
    "plan": ("plan_version", "plan_versions"),
    "change_request": ("proposed_change", "change_requests"),
    "execution_event": ("execution_event", "execution_events"),
}


@dataclass(frozen=True)
class UpsertResult:
    nodes_created: int
    edges_created: int

    def __add__(self, other: "UpsertResult") -> "UpsertResult":
        return UpsertResult(
            self.nodes_created + other.nodes_created,
            self.edges_created + other.edges_created,
        )


def concept_key(label: str) -> str:
    """Normalised slug for free-text concept dedup. Exact-key only (no fuzzy merge in v1)."""
    slug = re.sub(r"[^\w\s-]", "", (label or "").lower())
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = slug.strip("-")
    return (slug[:380] or "concept")


def upsert_node(
    db: Session,
    *,
    project_id: int,
    node_type: str,
    label: str,
    entity_table: str | None = None,
    entity_id: int | None = None,
    canonical_key: str | None = None,
    metadata: dict | None = None,
) -> tuple[KnowledgeNode, bool]:
    """Return (node, created). Idempotent on (project_id, node_type, canonical_key)."""
    key = (canonical_key or f"{entity_table}:{entity_id}")[:400]
    node = db.scalar(
        select(KnowledgeNode).where(
            KnowledgeNode.project_id == project_id,
            KnowledgeNode.node_type == node_type,
            KnowledgeNode.canonical_key == key,
        )
    )
    text = (label or "").strip()[:300] or key[:300] or node_type
    if node is not None:
        node.label = text
        if metadata is not None:
            node.node_metadata = metadata
        return node, False
    node = KnowledgeNode(
        project_id=project_id,
        node_type=node_type,
        entity_table=entity_table,
        entity_id=entity_id,
        label=text,
        canonical_key=key,
        node_metadata=metadata or {},
    )
    db.add(node)
    db.flush()
    return node, True


def upsert_edge(
    db: Session,
    *,
    project_id: int,
    source: KnowledgeNode,
    target: KnowledgeNode,
    relation_type: str,
    reason: str,
    extraction_method: str = "deterministic",
    confidence: float = 1.0,
    verification_status: str = "verified",
    created_by: str = CREATED_BY,
    evidence_source_id: int | None = None,
    evidence_text: str | None = None,
) -> bool:
    """Return True if a new edge was inserted, False if it already existed (or is a self-loop)."""
    if source.id == target.id:
        return False
    exists = db.scalar(
        select(KnowledgeEdge.id).where(
            KnowledgeEdge.project_id == project_id,
            KnowledgeEdge.source_node_id == source.id,
            KnowledgeEdge.target_node_id == target.id,
            KnowledgeEdge.relation_type == relation_type,
        )
    )
    if exists is not None:
        return False
    db.add(
        KnowledgeEdge(
            project_id=project_id,
            source_node_id=source.id,
            target_node_id=target.id,
            relation_type=relation_type[:40],
            reason=((reason or "").strip()[:500] or "derived edge"),
            extraction_method=extraction_method[:20],
            confidence=confidence,
            verification_status=verification_status[:20],
            created_by=created_by[:60],
            evidence_source_id=evidence_source_id,
            evidence_text=evidence_text,
        )
    )
    db.flush()
    return True


def build_deterministic_graph(db: Session, project_id: int) -> UpsertResult:
    """Rebuild the FK-derived graph for one project. Safe to call repeatedly."""
    nodes = edges = 0

    def add_node(**kwargs) -> KnowledgeNode:
        nonlocal nodes
        node, created = upsert_node(db, project_id=project_id, **kwargs)
        nodes += int(created)
        return node

    def add_edge(**kwargs) -> None:
        nonlocal edges
        edges += int(upsert_edge(db, project_id=project_id, **kwargs))

    by_entity: dict[tuple[str, int], KnowledgeNode] = {}

    sources = {
        s.id: add_node(node_type="source", entity_table="sources", entity_id=s.id, label=s.title)
        for s in db.scalars(select(Source).where(Source.project_id == project_id))
    }
    for source in sources.values():
        by_entity[(source.entity_table or "", source.entity_id or 0)] = source

    requirements: dict[int, KnowledgeNode] = {}
    for req in db.scalars(
        select(Requirement).where(Requirement.project_id == project_id, Requirement.status != "rejected")
    ):
        node = add_node(
            node_type="requirement", entity_table="requirements", entity_id=req.id, label=req.text,
            metadata={"type": req.type, "status": req.status, "priority": req.priority},
        )
        requirements[req.id] = node
        by_entity[("requirements", req.id)] = node
        if req.source_id in sources:
            add_edge(
                source=node, target=sources[req.source_id], relation_type="DERIVED_FROM",
                reason=f"requirements.source_id = {req.source_id}",
            )

    stories: dict[int, KnowledgeNode] = {}
    for story in db.scalars(select(UserStory).where(UserStory.project_id == project_id)):
        node = add_node(
            node_type="story", entity_table="user_stories", entity_id=story.id, label=story.text,
            metadata={"review_status": story.review_status},
        )
        stories[story.id] = node
        by_entity[("user_stories", story.id)] = node
        if story.requirement_id in requirements:
            add_edge(
                source=requirements[story.requirement_id], target=node, relation_type="HAS_STORY",
                reason=f"user_stories.requirement_id = {story.requirement_id}",
            )

    members = {
        m.id: add_node(node_type="member", entity_table="team_members", entity_id=m.id, label=m.name)
        for m in db.scalars(select(TeamMember).where(TeamMember.project_id == project_id))
    }
    for member in members.values():
        by_entity[("team_members", member.entity_id or 0)] = member

    milestones = {
        m.id: add_node(
            node_type="milestone", entity_table="project_milestones", entity_id=m.id, label=m.title,
            metadata={"status": m.status},
        )
        for m in db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == project_id))
    }
    for milestone in milestones.values():
        by_entity[("project_milestones", milestone.entity_id or 0)] = milestone

    tasks: dict[int, KnowledgeNode] = {}
    for task in db.scalars(
        select(Task).where(Task.project_id == project_id, Task.review_status == "approved")
    ):
        node = add_node(
            node_type="task", entity_table="tasks", entity_id=task.id, label=task.title,
            metadata={"status": task.status, "is_critical": task.is_critical},
        )
        tasks[task.id] = node
        by_entity[("tasks", task.id)] = node
        if task.story_id in stories:
            add_edge(
                source=stories[task.story_id], target=node, relation_type="CONTAINS_TASK",
                reason=f"tasks.story_id = {task.story_id}",
            )
        if task.assignee_member_id in members:
            add_edge(
                source=node, target=members[task.assignee_member_id], relation_type="ASSIGNED_TO",
                reason=f"tasks.assignee_member_id = {task.assignee_member_id}",
            )
        if task.milestone_id in milestones:
            add_edge(
                source=node, target=milestones[task.milestone_id], relation_type="BELONGS_TO_MILESTONE",
                reason=f"tasks.milestone_id = {task.milestone_id}",
            )

    for dep in db.scalars(
        select(TaskDependency).join(Task, Task.id == TaskDependency.task_id).where(
            Task.project_id == project_id
        )
    ):
        if dep.task_id in tasks and dep.depends_on_task_id in tasks:
            add_edge(
                source=tasks[dep.task_id], target=tasks[dep.depends_on_task_id],
                relation_type="DEPENDS_ON", reason="task_dependencies row",
            )

    for risk in db.scalars(
        select(Risk).where(Risk.project_id == project_id, Risk.status != "dismissed")
    ):
        risk_node = add_node(
            node_type="risk", entity_table="risks", entity_id=risk.id, label=risk.title,
            metadata={"severity": risk.severity, "likelihood": risk.likelihood, "status": risk.status},
        )
        by_entity[("risks", risk.id)] = risk_node
        for ref in (risk.evidence_refs or []):
            if not isinstance(ref, dict) or ref.get("type") != "task":
                continue
            raw_id = ref.get("id")
            if not str(raw_id).isdigit():
                continue
            target = tasks.get(int(raw_id))
            if target is not None:
                add_edge(
                    source=risk_node, target=target, relation_type="INDICATES_RISK",
                    reason="risks.evidence_refs",
                )

    event_nodes: dict[int, KnowledgeNode] = {}
    for event in db.scalars(select(ExecutionEvent).where(ExecutionEvent.project_id == project_id)):
        node = add_node(
            node_type="execution_event", entity_table="execution_events", entity_id=event.id,
            label=event.summary,
            metadata={"event_type": event.event_type, "category": event.category,
                      "severity": event.severity},
        )
        event_nodes[event.id] = node
        by_entity[("execution_events", event.id)] = node
        if event.target_task_id in tasks:
            add_edge(
                source=node, target=tasks[event.target_task_id], relation_type="AFFECTS",
                reason=f"execution_events.target_task_id = {event.target_task_id}",
            )
        if event.milestone_id in milestones:
            add_edge(
                source=node, target=milestones[event.milestone_id], relation_type="AFFECTS",
                reason=f"execution_events.milestone_id = {event.milestone_id}",
            )

    change_nodes: dict[int, KnowledgeNode] = {}
    for change in db.scalars(select(ChangeRequest).where(ChangeRequest.project_id == project_id)):
        node = add_node(
            node_type="proposed_change", entity_table="change_requests", entity_id=change.id,
            label=f"Change #{change.id}: {change.reason[:80]}",
            metadata={"kind": change.kind, "status": change.status},
        )
        change_nodes[change.id] = node
        by_entity[("change_requests", change.id)] = node
        if change.target_task_id in tasks:
            add_edge(
                source=node, target=tasks[change.target_task_id], relation_type="CAUSED_CHANGE",
                reason=f"change_requests.target_task_id = {change.target_task_id}",
            )

    plan_versions: dict[int, KnowledgeNode] = {}
    for version in db.scalars(select(PlanVersion).where(PlanVersion.project_id == project_id)):
        node = add_node(
            node_type="plan_version", entity_table="plan_versions", entity_id=version.id,
            label=f"Plan v{version.version}", metadata={"status": version.status},
        )
        plan_versions[version.id] = node
        by_entity[("plan_versions", version.id)] = node

    for decision in db.scalars(select(Decision).where(Decision.project_id == project_id)):
        node = add_node(
            node_type="decision", entity_table="decisions", entity_id=decision.id,
            label=decision.title or f"Decision #{decision.id}",
            metadata={"decision": decision.decision, "subject_type": decision.subject_type,
                      "subject_id": decision.subject_id},
        )
        by_entity[("decisions", decision.id)] = node
        mapped = DECISION_SUBJECTS.get((decision.subject_type or "").lower())
        if mapped is not None and decision.subject_id is not None:
            target = by_entity.get((mapped[1], decision.subject_id))
            if target is not None:
                add_edge(
                    source=node, target=target, relation_type="RELATED_TO",
                    reason=(f"decisions.subject_type={decision.subject_type} "
                            f"subject_id={decision.subject_id} decision={decision.decision}"),
                )
        if decision.source_event_id in event_nodes:
            add_edge(
                source=node, target=event_nodes[decision.source_event_id], relation_type="RELATED_TO",
                reason=f"decisions.source_event_id = {decision.source_event_id}",
            )
        if decision.source_change_id in change_nodes:
            add_edge(
                source=node, target=change_nodes[decision.source_change_id], relation_type="RELATED_TO",
                reason=f"decisions.source_change_id = {decision.source_change_id}",
            )

    return UpsertResult(nodes_created=nodes, edges_created=edges)

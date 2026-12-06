"""GraphRAG: grounded retrieval that combines the knowledge graph with project notes.

There is deliberately **no LLM call** in this module. The output is a bounded, cited context
bundle that an agent (or an API caller) may phrase into prose later; the bundle itself contains
only rows that exist in PostgreSQL for the requested project.

Pipeline:
  1. normalise the question into search terms (deterministic, stopword-filtered);
  2. retrieve existing project notes with ``search_project_notes`` (reused, never replaced);
  3. anchor nodes from note hits and from a ranked label/type search;
  4. traverse each anchor with the bounded, project-scoped ``subgraph_around``;
  5. rank and cap entities/relationships, then build evidence, citations and reasoning paths.

Every relationship carries its ``KnowledgeEdge`` id, so a caller can verify a claim against the
database. Candidate (LLM-extracted) edges stay visibly candidate and lower the confidence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import KnowledgeEdge, KnowledgeNode
from app.memory.retrieval import search_project_notes
from app.services.knowledge_graph_query import (
    MAX_NODES,
    MAX_QUESTION_CHARS,
    node_dict,
    node_score,
    query_terms,
    search_nodes,
    subgraph_around,
)

MAX_ANCHORS = 8
MAX_ENTITIES = 40
MAX_RELATIONSHIPS = 40
MAX_EVIDENCE = 10
MAX_REASONING_PATHS = 15
TRAVERSAL_DEPTH = 2

# Note source name -> the entity table its knowledge node uses.
_NOTE_ENTITY_TABLES: dict[str, str] = {
    "Source": "sources",
    "ExecutionEvent": "execution_events",
    "Decision": "decisions",
}

# Relation types that answer "what depends on / blocks / affects this?" first.
_RELATION_RELEVANCE: dict[str, int] = {
    "DEPENDS_ON": 5,
    "BLOCKED_BY": 5,
    "INDICATES_RISK": 5,
    "AFFECTS": 4,
    "CAUSED_CHANGE": 4,
    "CREATED_RISK": 4,
    "CONTAINS_TASK": 3,
    "HAS_STORY": 3,
    "ASSIGNED_TO": 3,
    "BELONGS_TO_MILESTONE": 2,
    "DERIVED_FROM": 2,
    "HAS_REQUIREMENT": 2,
    "RELATED_TO": 1,
}


@dataclass(frozen=True)
class GraphRAGResult:
    """A bounded, evidence-grounded context bundle for one project."""

    entities: list[dict[str, Any]] = field(default_factory=list)
    relationships: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    reasoning_path: list[str] = field(default_factory=list)
    confidence: str = "low"
    truncated: bool = False
    terms: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def grounded(self) -> bool:
        """True when there is at least one database-backed citation."""
        return bool(self.citations)


def _relationship_score(
    edge: KnowledgeEdge,
    *,
    nodes: dict[int, KnowledgeNode],
    terms: list[str],
) -> tuple[float, ...]:
    source = nodes.get(edge.source_node_id)
    target = nodes.get(edge.target_node_id)
    term_hits = 0
    for node in (source, target):
        if node is not None:
            term_hits += node_score(node, terms)
    return (
        -_RELATION_RELEVANCE.get(edge.relation_type, 0),
        -term_hits,
        -float(edge.confidence or 0.0),
        edge.id,
    )


def _confidence(relationships: list[dict[str, Any]]) -> str:
    if not relationships:
        return "low"
    statuses = {row["verification_status"] for row in relationships}
    if statuses == {"verified"}:
        return "high"
    if "candidate" in statuses:
        return "medium"
    return "low"


def _note_citation(note: dict[str, Any]) -> str:
    source = note.get("source") or "Note"
    note_id = note.get("id")
    return f"note:{source}:{note_id}" if note_id is not None else f"note:{source}"


def answer_from_graph(
    db: Session, *, project_id: int, question: str
) -> GraphRAGResult:
    """Return a grounded graph context for *question* inside one project.

    The function never reads another project's rows and never invents facts. Invalid input is
    reported through ``result.error`` instead of raising. Database errors are left to the caller
    (a retryable failure must not look like an empty answer).
    """
    question = (question or "").strip()
    if not question:
        return GraphRAGResult(error="empty_question")
    if len(question) > MAX_QUESTION_CHARS:
        return GraphRAGResult(error="question_too_long")

    terms = query_terms(question)
    if not terms:
        return GraphRAGResult(error="no_search_terms", terms=[])

    # 1. Reuse the existing project-notes retrieval (keyword search; never replaced by GraphRAG).
    note_query = " ".join(terms)
    note_matches = [
        note
        for note in search_project_notes(db, project_id, note_query, limit=5)
        if isinstance(note, dict)
    ]

    # 2. Anchor nodes: label/type matches plus the graph nodes behind matching notes.
    anchor_ids: list[int] = [node.id for node in search_nodes(
        db, project_id=project_id, query=note_query, limit=12
    )]
    for note in note_matches:
        entity_table = _NOTE_ENTITY_TABLES.get(note.get("source") or "")
        entity_id = note.get("id")
        if entity_table is None or entity_id is None:
            continue
        try:
            entity_id_int = int(entity_id)
        except (TypeError, ValueError):
            continue
        anchor_id = db.scalar(
            select(KnowledgeNode.id).where(
                KnowledgeNode.project_id == project_id,
                KnowledgeNode.entity_table == entity_table,
                KnowledgeNode.entity_id == entity_id_int,
            )
        )
        if anchor_id is not None:
            anchor_ids.append(int(anchor_id))

    unique_anchors = list(dict.fromkeys(anchor_ids))[:MAX_ANCHORS]
    if not unique_anchors:
        return GraphRAGResult(terms=terms)

    # 3. Bounded, project-scoped traversal from every anchor.
    nodes: dict[int, KnowledgeNode] = {}
    edges: dict[tuple[int, int, str], KnowledgeEdge] = {}
    truncated = False
    for anchor_id in unique_anchors:
        subgraph = subgraph_around(
            db, project_id=project_id, start_node_id=anchor_id, depth=TRAVERSAL_DEPTH
        )
        truncated = truncated or subgraph.truncated
        for node in subgraph.nodes:
            if node.project_id == project_id:  # defensive belt-and-braces
                nodes[node.id] = node
        for edge in subgraph.edges:
            if edge.project_id == project_id:
                edges[(edge.source_node_id, edge.target_node_id, edge.relation_type)] = edge
        if len(nodes) > MAX_NODES:
            truncated = True
            break

    # 4. Rank entities, keeping anchors ahead of incidental neighbours.
    anchor_set = set(unique_anchors)
    ranked_nodes = sorted(
        nodes.values(),
        key=lambda node: (
            0 if node.id in anchor_set else 1,
            -node_score(node, terms),
            node.id,
        ),
    )
    if len(ranked_nodes) > MAX_ENTITIES:
        truncated = True
        ranked_nodes = ranked_nodes[:MAX_ENTITIES]
    kept_ids = {node.id for node in ranked_nodes}

    scored_edges = sorted(
        (
            edge
            for edge in edges.values()
            if edge.source_node_id in kept_ids and edge.target_node_id in kept_ids
        ),
        key=lambda edge: _relationship_score(edge, nodes=nodes, terms=terms),
    )
    if len(scored_edges) > MAX_RELATIONSHIPS:
        truncated = True
        scored_edges = scored_edges[:MAX_RELATIONSHIPS]

    relationships = [
        {
            "id": edge.id,
            "citation": f"knowledge_edge:{edge.id}",
            "source_node_id": edge.source_node_id,
            "target_node_id": edge.target_node_id,
            "relation_type": edge.relation_type,
            "extraction_method": edge.extraction_method,
            "confidence": edge.confidence,
            "verification_status": edge.verification_status,
            "reason": edge.reason,
        }
        for edge in scored_edges
    ]

    # 5. Evidence and citations. Notes are project-scoped by search_project_notes itself.
    evidence: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    for note in note_matches[:4]:
        created_at = note.get("created_at")
        evidence.append(
            {
                "citation": _note_citation(note),
                "kind": note.get("kind"),
                "source": note.get("source"),
                "id": note.get("id"),
                "title": note.get("title"),
                "snippet": note.get("snippet"),
                "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else created_at,
            }
        )
        citations.append(
            {
                "citation": _note_citation(note),
                "type": "note",
                "source": note.get("source"),
                "id": note.get("id"),
            }
        )
    for edge in scored_edges:
        if edge.evidence_text:
            evidence.append(
                {
                    "citation": f"knowledge_edge:{edge.id}",
                    "kind": "evidence_text",
                    "source": "KnowledgeEdge",
                    "id": edge.id,
                    "title": f"{edge.relation_type} ({edge.extraction_method})",
                    "snippet": edge.evidence_text[:240],
                    "verification_status": edge.verification_status,
                }
            )
        citations.append(
            {
                "citation": f"knowledge_edge:{edge.id}",
                "type": "edge",
                "id": edge.id,
                "source_node_id": edge.source_node_id,
                "target_node_id": edge.target_node_id,
                "relation_type": edge.relation_type,
                "verification_status": edge.verification_status,
            }
        )

    # 6. Deterministic reasoning paths; every segment names a real edge id.
    node_map = {node.id: node for node in ranked_nodes}
    reasoning_path: list[str] = []
    for edge in scored_edges[:MAX_REASONING_PATHS]:
        source = node_map.get(edge.source_node_id)
        target = node_map.get(edge.target_node_id)
        if source is None or target is None:
            continue
        reasoning_path.append(
            f"[e{edge.id}] {source.label[:60]} --[{edge.relation_type}]--> "
            f"{target.label[:60]} ({edge.verification_status}, {edge.extraction_method})"
        )

    return GraphRAGResult(
        entities=[node_dict(node) for node in ranked_nodes],
        relationships=relationships,
        evidence=evidence[:MAX_EVIDENCE],
        citations=citations,
        reasoning_path=reasoning_path,
        confidence=_confidence(relationships),
        truncated=truncated,
        terms=terms,
    )


def question_looks_like_instruction(question: str) -> bool:
    """Flag obvious prompt-injection phrasing in a question.

    GraphRAG performs no LLM call, so this is advisory only; it exists for callers that pass the
    question on to a model and want a cheap pre-check before wrapping it as untrusted data.
    """
    return bool(
        re.search(
            r"\b(ignore|disregard|forget)\b.{0,40}\b(instruction|prompt|rule)s?\b"
            r"|\bsystem\s*:|\bdeveloper\s*:",
            question or "",
            flags=re.IGNORECASE | re.DOTALL,
        )
    )

"""Project-scoped read helpers for the knowledge graph.

Every public function takes an explicit ``project_id`` and filters on it. This module never
writes data and never calls an LLM: it is the controlled read surface used by GraphRAG and,
later, by graph APIs. Traversal is bounded by ``MAX_DEPTH``/``MAX_NODES``/``MAX_EDGES`` so a
dense or corrupted graph can never produce an unbounded response.

Security notes:
  * a start node from another project is treated as missing (empty result), not followed;
  * the recursive walk joins ``knowledge_nodes`` on ``project_id`` so even a corrupt edge row
    cannot pull a foreign node into the result;
  * ``ILIKE`` terms are escaped, so user input cannot act as a wildcard.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func as sa_func
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session, aliased

from app.db.models import (
    KnowledgeEdge,
    KnowledgeExtractionRun,
    KnowledgeNode,
)

MAX_DEPTH = 3
MAX_NODES = 200
MAX_EDGES = 400
MAX_LIMIT = 100
MAX_QUESTION_CHARS = 500

NODE_TYPES: tuple[str, ...] = (
    "source",
    "requirement",
    "story",
    "task",
    "member",
    "milestone",
    "risk",
    "execution_event",
    "proposed_change",
    "plan_version",
    "decision",
    "concept",
)

# Singular/plural and synonym -> stored node_type, so "what risks?" anchors risk nodes.
NODE_TYPE_ALIASES: dict[str, str] = {
    **{t: t for t in NODE_TYPES},
    "risks": "risk",
    "tasks": "task",
    "stories": "story",
    "story": "story",
    "requirements": "requirement",
    "requirement": "requirement",
    "sources": "source",
    "source": "source",
    "members": "member",
    "people": "member",
    "team": "member",
    "milestones": "milestone",
    "events": "execution_event",
    "event": "execution_event",
    "blockers": "execution_event",
    "blocker": "execution_event",
    "changes": "proposed_change",
    "change": "proposed_change",
    "plans": "plan_version",
    "plan": "plan_version",
    "decisions": "decision",
    "decision": "decision",
    "concepts": "concept",
    "concept": "concept",
}

# Words that carry no graph signal. Kept small and English-only; Arabic tokens are kept.
STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is", "are",
        "was", "were", "be", "been", "being", "what", "which", "who", "whom", "this", "that",
        "these", "those", "it", "its", "as", "at", "by", "from", "about", "into", "over",
        "after", "before", "has", "have", "had", "do", "does", "did", "can", "could", "should",
        "would", "will", "shall", "may", "might", "there", "their", "them", "they", "we", "our",
        "you", "your", "i", "me", "my", "how", "why", "when", "where", "any", "all", "some",
        "please", "show", "tell", "give", "list", "find", "get", "related", "relate", "link",
    }
)


@dataclass(frozen=True)
class Subgraph:
    nodes: list[KnowledgeNode]
    edges: list[KnowledgeEdge]
    truncated: bool = False


# The production traversal. Kept as a module constant so tests can EXPLAIN the exact query.
TRAVERSAL_SQL = text(
    """
    WITH RECURSIVE walk(node_id, hop) AS (
        SELECT CAST(:start_id AS INTEGER), 0
        UNION
        SELECT CASE WHEN e.source_node_id = w.node_id
                    THEN e.target_node_id ELSE e.source_node_id END,
               w.hop + 1
        FROM walk w
        JOIN knowledge_edges e
          ON e.project_id = :project_id
         AND (e.source_node_id = w.node_id OR e.target_node_id = w.node_id)
        JOIN knowledge_nodes n
          ON n.id = CASE WHEN e.source_node_id = w.node_id
                         THEN e.target_node_id ELSE e.source_node_id END
         AND n.project_id = :project_id
        WHERE w.hop < :depth
    )
    SELECT node_id, MIN(hop) AS hop
    FROM walk
    GROUP BY node_id
    ORDER BY hop, node_id
    LIMIT :limit
    """
)


def query_terms(query: str | None, *, max_terms: int = 8) -> list[str]:
    """Normalise a question into deterministic search terms (no stemming, no embeddings)."""
    tokens = re.findall(r"[^\W_]+", (query or "").lower(), flags=re.UNICODE)
    terms: list[str] = []
    for token in tokens:
        if len(token) < 3 and not re.search(r"[\u0600-\u06FF]", token):
            continue
        if token in STOPWORDS and not re.search(r"[\u0600-\u06FF]", token):
            continue
        if token not in terms:
            terms.append(token)
        if len(terms) >= max_terms:
            break
    return terms


def _clamp(value: Any, *, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return low
    return max(low, min(number, high))


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def node_dict(node: KnowledgeNode) -> dict[str, Any]:
    return {
        "id": node.id,
        "project_id": node.project_id,
        "node_type": node.node_type,
        "entity_table": node.entity_table,
        "entity_id": node.entity_id,
        "label": node.label,
        "canonical_key": node.canonical_key,
        "metadata": node.node_metadata,
    }


def edge_dict(edge: KnowledgeEdge) -> dict[str, Any]:
    return {
        "id": edge.id,
        "project_id": edge.project_id,
        "source_node_id": edge.source_node_id,
        "target_node_id": edge.target_node_id,
        "relation_type": edge.relation_type,
        "extraction_method": edge.extraction_method,
        "confidence": edge.confidence,
        "verification_status": edge.verification_status,
        "reason": edge.reason,
        "evidence_source_id": edge.evidence_source_id,
        "evidence_text": edge.evidence_text,
    }


def get_node(db: Session, *, project_id: int, node_id: int) -> KnowledgeNode | None:
    """Return the node only when it belongs to *project_id*."""
    return db.scalar(
        select(KnowledgeNode).where(
            KnowledgeNode.id == node_id,
            KnowledgeNode.project_id == project_id,
        )
    )


def direct_relationships(
    db: Session, *, project_id: int, entity_table: str, entity_id: int
) -> dict[str, Any]:
    """Return the 1-hop neighbours of ``entity_table:entity_id`` inside one project.

    Returns ``{"error": ...}`` when the entity has no node in this project, so a caller can
    distinguish "unknown" from "no relationships". The payload includes a ``neighbors`` list
    with labels: an edge alone carries node ids, and an agent must be able to name what it
    connects without a second lookup.
    """
    node_id = db.scalar(
        select(KnowledgeNode.id).where(
            KnowledgeNode.project_id == project_id,
            KnowledgeNode.entity_table == entity_table,
            KnowledgeNode.entity_id == entity_id,
        )
    )
    if node_id is None:
        return {"error": f"no knowledge node for {entity_table}.{entity_id}"}
    detail = node_detail(db, project_id=project_id, node_id=int(node_id))
    if detail is None:  # the node was deleted between the two reads
        return {"error": f"no knowledge node for {entity_table}.{entity_id}"}
    return detail


def node_detail(db: Session, *, project_id: int, node_id: int) -> dict[str, Any] | None:
    """Detail for one project node plus its 1-hop neighbours.

    Returns None when the node does not belong to *project_id*. Both edge endpoints are checked
    against the project, so a corrupt cross-project edge cannot leak a foreign node.
    """
    node = get_node(db, project_id=project_id, node_id=node_id)
    if node is None:
        return None

    source_node = aliased(KnowledgeNode)
    target_node = aliased(KnowledgeNode)
    both_local = (
        select(KnowledgeEdge)
        .join(source_node, source_node.id == KnowledgeEdge.source_node_id)
        .join(target_node, target_node.id == KnowledgeEdge.target_node_id)
        .where(
            source_node.project_id == project_id,
            target_node.project_id == project_id,
            KnowledgeEdge.project_id == project_id,
        )
    )
    edges_out = list(db.scalars(both_local.where(KnowledgeEdge.source_node_id == node.id)
                                .order_by(KnowledgeEdge.id)))
    edges_in = list(db.scalars(both_local.where(KnowledgeEdge.target_node_id == node.id)
                               .order_by(KnowledgeEdge.id)))
    neighbour_ids = sorted(
        {edge.target_node_id for edge in edges_out} | {edge.source_node_id for edge in edges_in}
    )
    neighbours = list(
        db.scalars(
            select(KnowledgeNode)
            .where(KnowledgeNode.id.in_(neighbour_ids), KnowledgeNode.project_id == project_id)
            .order_by(KnowledgeNode.id)
        )
    ) if neighbour_ids else []
    return {
        "node": node_dict(node),
        "edges_out": [edge_dict(edge) for edge in edges_out],
        "edges_in": [edge_dict(edge) for edge in edges_in],
        "neighbors": [node_dict(item) for item in neighbours],
    }


def subgraph_around(
    db: Session, *, project_id: int, start_node_id: int, depth: int = 2
) -> Subgraph:
    """Return the subgraph reachable from *start_node_id* within *depth* hops.

    ``depth`` is clamped to ``[1, MAX_DEPTH]``. The start node must belong to *project_id*;
    otherwise the result is empty. Results are deterministic (hop, node id).
    """
    depth = _clamp(depth, low=1, high=MAX_DEPTH)
    if get_node(db, project_id=project_id, node_id=start_node_id) is None:
        return Subgraph(nodes=[], edges=[], truncated=False)

    walk_sql = TRAVERSAL_SQL
    rows = list(
        db.execute(
            walk_sql,
            {
                "start_id": start_node_id,
                "project_id": project_id,
                "depth": depth,
                "limit": MAX_NODES + 1,  # one extra row tells us whether we truncated
            },
        )
    )
    truncated = len(rows) > MAX_NODES
    node_ids = [int(row[0]) for row in rows[:MAX_NODES]]
    if not node_ids:
        return Subgraph(nodes=[], edges=[], truncated=False)

    nodes = list(
        db.scalars(
            select(KnowledgeNode)
            .where(
                KnowledgeNode.id.in_(node_ids),
                KnowledgeNode.project_id == project_id,
            )
            .order_by(KnowledgeNode.id)
        )
    )
    edges = list(
        db.scalars(
            select(KnowledgeEdge)
            .where(
                KnowledgeEdge.project_id == project_id,
                KnowledgeEdge.source_node_id.in_(node_ids),
                KnowledgeEdge.target_node_id.in_(node_ids),
            )
            .order_by(KnowledgeEdge.id)
            .limit(MAX_EDGES + 1)
        )
    )
    if len(edges) > MAX_EDGES:
        edges = edges[:MAX_EDGES]
        truncated = True
    return Subgraph(nodes=nodes, edges=edges, truncated=truncated)


def node_score(node: KnowledgeNode, terms: list[str]) -> int:
    label = (node.label or "").lower()
    metadata = node.node_metadata or {}
    metadata_text = " ".join(str(value) for value in metadata.values()).lower()
    score = 0
    for term in terms:
        if term in label:
            score += 3
            if label.startswith(term) or f" {term}" in label:
                score += 1
        if term == node.node_type:
            score += 2
        if term in metadata_text:
            score += 1
    return score


def search_nodes(
    db: Session,
    *,
    project_id: int,
    query: str | None = None,
    node_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[KnowledgeNode]:
    """Search this project's nodes by label/metadata terms and/or exact ``node_type``.

    Results are ranked by term overlap, then by id, so callers get a stable order. ``offset``
    enables deterministic paging without changing the default single-page behaviour.
    """
    limit = _clamp(limit, low=1, high=MAX_LIMIT)
    offset = _clamp(offset, low=0, high=100_000)
    terms = query_terms(query)
    if query and not terms:
        return []

    stmt = select(KnowledgeNode).where(KnowledgeNode.project_id == project_id)
    if node_type:
        stmt = stmt.where(KnowledgeNode.node_type == node_type)
    if terms:
        type_targets = {
            NODE_TYPE_ALIASES[term] for term in terms if term in NODE_TYPE_ALIASES
        }
        filters = [KnowledgeNode.label.ilike(_like(term), escape="\\") for term in terms]
        if type_targets:
            filters.append(KnowledgeNode.node_type.in_(type_targets))
        stmt = stmt.where(or_(*filters))
        candidates = list(db.scalars(stmt))
        candidates.sort(key=lambda node: (-node_score(node, terms), node.id))
        return candidates[offset:offset + limit]
    return list(
        db.scalars(stmt.order_by(KnowledgeNode.id).offset(offset).limit(limit))
    )


def overview(db: Session, *, project_id: int) -> dict[str, Any]:
    """Node/edge counts by type plus the last successful rebuild for one project."""
    node_counts = list(
        db.execute(
            select(KnowledgeNode.node_type, sa_func.count(KnowledgeNode.id))
            .where(KnowledgeNode.project_id == project_id)
            .group_by(KnowledgeNode.node_type)
            .order_by(KnowledgeNode.node_type)
        )
    )
    edge_counts = list(
        db.execute(
            select(KnowledgeEdge.relation_type, sa_func.count(KnowledgeEdge.id))
            .where(KnowledgeEdge.project_id == project_id)
            .group_by(KnowledgeEdge.relation_type)
            .order_by(KnowledgeEdge.relation_type)
        )
    )
    last_run = db.scalar(
        select(KnowledgeExtractionRun.finished_at)
        .where(
            KnowledgeExtractionRun.project_id == project_id,
            KnowledgeExtractionRun.status == "done",
        )
        .order_by(KnowledgeExtractionRun.finished_at.desc())
        .limit(1)
    )
    return {
        "total_nodes": sum(count for _, count in node_counts),
        "total_edges": sum(count for _, count in edge_counts),
        "nodes_by_type": {name: count for name, count in node_counts},
        "edges_by_type": {name: count for name, count in edge_counts},
        "last_rebuilt_at": last_run.isoformat() if last_run else None,
    }

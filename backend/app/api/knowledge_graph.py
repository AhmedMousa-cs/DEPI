"""Project-scoped knowledge-graph API.

Every route resolves the project from the URL and every query filters on it. A numeric node or
edge id from another project is a 404, never a read. Only a PM may trigger a rebuild or review a
candidate edge; the graph itself is read-only for everyone else with project access.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.audit import user_actor, write_audit
from app.auth.dependencies import require_project_access, require_role
from app.db.models import Job, KnowledgeEdge, KnowledgeNode, User
from app.db.session import get_db
from app.schemas.job import JobOut
from app.schemas.knowledge_graph import (
    CandidateEdgeOut,
    EdgeReviewIn,
    GraphQueryIn,
    GraphRAGOut,
    KnowledgeEdgeOut,
    KnowledgeNodeDetailOut,
    KnowledgeNodeListOut,
    KnowledgeNodeOut,
    KnowledgeOverviewOut,
    KnowledgeSubgraphOut,
)
from app.services import graphrag, knowledge_graph_query
from app.services.knowledge_graph_job import JOB_TYPE, enqueue_rebuild
from app.services.knowledge_graph_query import (
    MAX_LIMIT,
    NODE_TYPES,
    edge_dict,
    get_node,
    node_detail,
    node_dict,
    search_nodes,
    subgraph_around,
)

router = APIRouter(prefix="/projects/{project_id}/knowledge-graph", tags=["knowledge-graph"])

REVIEW_STATUSES = ("candidate", "verified", "rejected")


def _nodes(items) -> list[KnowledgeNodeOut]:
    return [KnowledgeNodeOut(**node_dict(node)) for node in items]


def _edges(items) -> list[KnowledgeEdgeOut]:
    return [KnowledgeEdgeOut(**edge_dict(edge)) for edge in items]


@router.get("/overview", response_model=KnowledgeOverviewOut)
def get_overview(project_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_project_access)):
    get_project_or_404(db, project_id)
    return knowledge_graph_query.overview(db, project_id=project_id)


@router.get("/nodes", response_model=KnowledgeNodeListOut)
def list_nodes(
    project_id: int,
    q: str | None = Query(default=None, max_length=200),
    node_type: str | None = Query(default=None, max_length=30),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0, le=100_000),
    db: Session = Depends(get_db),
    user: User = Depends(require_project_access),
):
    get_project_or_404(db, project_id)
    if node_type is not None and node_type not in NODE_TYPES:
        raise HTTPException(422, f"node_type must be one of: {', '.join(NODE_TYPES)}")
    items = search_nodes(
        db, project_id=project_id, query=q, node_type=node_type, limit=limit, offset=offset
    )
    return KnowledgeNodeListOut(
        items=_nodes(items), limit=limit, offset=offset, truncated=len(items) == limit
    )


@router.get("/nodes/{node_id}", response_model=KnowledgeNodeDetailOut)
def get_node_detail(project_id: int, node_id: int, db: Session = Depends(get_db),
                    user: User = Depends(require_project_access)):
    get_project_or_404(db, project_id)
    detail = node_detail(db, project_id=project_id, node_id=node_id)
    if detail is None:
        raise HTTPException(404, "Knowledge node not found")
    return KnowledgeNodeDetailOut(
        node=KnowledgeNodeOut(**detail["node"]),
        edges_out=[KnowledgeEdgeOut(**row) for row in detail["edges_out"]],
        edges_in=[KnowledgeEdgeOut(**row) for row in detail["edges_in"]],
        neighbors=[KnowledgeNodeOut(**row) for row in detail["neighbors"]],
    )


@router.get("/nodes/{node_id}/subgraph", response_model=KnowledgeSubgraphOut)
def get_subgraph(project_id: int, node_id: int, depth: int = Query(default=2, ge=1),
                 db: Session = Depends(get_db),
                 user: User = Depends(require_project_access)):
    get_project_or_404(db, project_id)
    if get_node(db, project_id=project_id, node_id=node_id) is None:
        raise HTTPException(404, "Knowledge node not found")
    result = subgraph_around(db, project_id=project_id, start_node_id=node_id, depth=depth)
    return KnowledgeSubgraphOut(
        nodes=_nodes(result.nodes), edges=_edges(result.edges), truncated=result.truncated
    )


@router.post("/query", response_model=GraphRAGOut)
def query_graph(project_id: int, body: GraphQueryIn, db: Session = Depends(get_db),
                user: User = Depends(require_project_access)):
    get_project_or_404(db, project_id)
    return GraphRAGOut(**asdict(graphrag.answer_from_graph(
        db, project_id=project_id, question=body.question
    )))


@router.post("/rebuild", response_model=JobOut, status_code=202)
def trigger_rebuild(project_id: int, db: Session = Depends(get_db),
                    user: User = Depends(require_role("PM"))):
    get_project_or_404(db, project_id)
    job = enqueue_rebuild(db, project_id=project_id, trigger="manual", created_by=user.id)
    if job is None:
        job = db.scalar(
            select(Job).where(
                Job.project_id == project_id,
                Job.type == JOB_TYPE,
                Job.status.in_(["queued", "running"]),
            ).order_by(Job.id.desc())
        )
        if job is None:  # a rebuild finished between the two statements
            job = enqueue_rebuild(db, project_id=project_id, trigger="manual", created_by=user.id)
    else:
        write_audit(
            db, user_actor(user), "knowledge_graph.rebuild_triggered", "project", project_id,
            after={"trigger": "manual", "job_id": job.id},
        )
    db.commit()
    db.refresh(job)
    return job


@router.get("/candidates", response_model=list[CandidateEdgeOut])
def list_candidates(project_id: int, status: str = Query(default="candidate"),
                    limit: int = Query(default=100, ge=1, le=200),
                    db: Session = Depends(get_db),
                    user: User = Depends(require_role("PM"))):
    get_project_or_404(db, project_id)
    if status not in REVIEW_STATUSES:
        raise HTTPException(422, f"status must be one of: {', '.join(REVIEW_STATUSES)}")
    edges = list(
        db.scalars(
            select(KnowledgeEdge)
            .where(KnowledgeEdge.project_id == project_id,
                   KnowledgeEdge.verification_status == status)
            .order_by(KnowledgeEdge.id)
            .limit(limit)
        )
    )
    node_ids = {edge.source_node_id for edge in edges} | {edge.target_node_id for edge in edges}
    labels = {
        row[0]: row[1]
        for row in db.execute(
            select(KnowledgeNode.id, KnowledgeNode.label).where(
                KnowledgeNode.project_id == project_id, KnowledgeNode.id.in_(node_ids)
            )
        )
    } if node_ids else {}
    return [
        CandidateEdgeOut(
            **edge_dict(edge),
            source_label=labels.get(edge.source_node_id),
            target_label=labels.get(edge.target_node_id),
            reviewed_by=edge.reviewed_by,
            reviewed_at=edge.reviewed_at,
        )
        for edge in edges
    ]


@router.post("/edges/{edge_id}/verify", response_model=CandidateEdgeOut)
def review_edge(project_id: int, edge_id: int, body: EdgeReviewIn,
                db: Session = Depends(get_db), user: User = Depends(require_role("PM"))):
    get_project_or_404(db, project_id)
    edge = db.scalar(
        select(KnowledgeEdge).where(
            KnowledgeEdge.id == edge_id, KnowledgeEdge.project_id == project_id
        )
    )
    if edge is None:
        raise HTTPException(404, "Knowledge edge not found")
    before = edge.verification_status
    edge.verification_status = body.decision
    edge.reviewed_by = user.id
    edge.reviewed_at = datetime.now(timezone.utc)
    write_audit(
        db, user_actor(user), "knowledge_graph.edge_reviewed", "knowledge_edge", edge.id,
        before={"verification_status": before},
        after={"verification_status": body.decision, "project_id": project_id},
    )
    db.commit()
    db.refresh(edge)
    labels = {
        row[0]: row[1]
        for row in db.execute(
            select(KnowledgeNode.id, KnowledgeNode.label).where(
                KnowledgeNode.project_id == project_id,
                KnowledgeNode.id.in_([edge.source_node_id, edge.target_node_id]),
            )
        )
    }
    return CandidateEdgeOut(
        **edge_dict(edge),
        source_label=labels.get(edge.source_node_id),
        target_label=labels.get(edge.target_node_id),
        reviewed_by=edge.reviewed_by,
        reviewed_at=edge.reviewed_at,
    )

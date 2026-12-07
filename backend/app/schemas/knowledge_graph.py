"""Pydantic contracts for the knowledge-graph API.

Request models forbid unknown fields. Response models mirror the read helpers exactly, so a
handler cannot accidentally add a field the caller did not ask for.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeNodeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    project_id: int
    node_type: str
    entity_table: str | None
    entity_id: int | None
    label: str
    canonical_key: str
    metadata: dict = Field(default_factory=dict)


class KnowledgeEdgeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    project_id: int
    source_node_id: int
    target_node_id: int
    relation_type: str
    extraction_method: str
    confidence: float
    verification_status: str
    reason: str | None
    evidence_source_id: int | None
    evidence_text: str | None


class CandidateEdgeOut(KnowledgeEdgeOut):
    source_label: str | None = None
    target_label: str | None = None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None


class KnowledgeOverviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_nodes: int
    total_edges: int
    nodes_by_type: dict[str, int]
    edges_by_type: dict[str, int]
    last_rebuilt_at: str | None


class KnowledgeNodeListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[KnowledgeNodeOut]
    limit: int
    offset: int
    truncated: bool


class KnowledgeNodeDetailOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node: KnowledgeNodeOut
    edges_out: list[KnowledgeEdgeOut]
    edges_in: list[KnowledgeEdgeOut]
    neighbors: list[KnowledgeNodeOut]


class KnowledgeSubgraphOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nodes: list[KnowledgeNodeOut]
    edges: list[KnowledgeEdgeOut]
    truncated: bool


class GraphQueryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=500)


class GraphRAGOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entities: list[dict]
    relationships: list[dict]
    evidence: list[dict]
    citations: list[dict]
    reasoning_path: list[str]
    confidence: Literal["low", "medium", "high"]
    truncated: bool
    terms: list[str]
    error: str | None = None


class EdgeReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["verified", "rejected"]

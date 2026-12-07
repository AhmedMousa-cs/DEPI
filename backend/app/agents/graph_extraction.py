"""LLM concept extraction over free-text notes/transcripts (structured output, no tool loop).

This is the ONLY place a knowledge-graph edge is produced by a model. It is structurally
candidate-only: the Pydantic schema the model fills in has no ``verification_status`` field, and
``save_candidate_edges`` hardcodes ``verification_status="candidate"``. Only the PM review
endpoint (``POST /projects/{id}/knowledge-graph/edges/{edge_id}/verify``) promotes an edge.

Source text is untrusted: it is wrapped with ``injection_guard.wrap_untrusted`` before it ever
reaches the model, and each ``exact_quote`` is checked with ``quotes.verify_quote``. An
unverified quote caps the confidence (``quotes.capped_confidence``) instead of dropping it.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.db.models import KnowledgeNode
from app.llm.runner import StructuredRun, run_structured
from app.services.injection_guard import wrap_untrusted
from app.services.knowledge_graph_builder import UpsertResult, concept_key, upsert_edge, upsert_node
from app.services.quotes import capped_confidence, verify_quote

log = logging.getLogger("nexus.graph_extraction")

AGENT = "graph_extraction"
PROMPT_VERSION = "graph_extraction_v1"
_PROMPT_PATH = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"

# Only tables a concept may attach to (never a raw id the model could use to cross projects).
RelatedTable = Literal["tasks", "requirements", "risks"]
RelationType = Literal["RELATED_TO", "AFFECTS", "INDICATES_RISK"]


class ExtractedConcept(BaseModel):
    """A draft concept/link proposed by the model. It has no status field by design."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    label: str = Field(min_length=2, max_length=200)
    related_to_entity_table: RelatedTable | None = None
    related_to_entity_id: int | None = Field(default=None, gt=0)
    relation_type: RelationType = "RELATED_TO"
    exact_quote: str = Field(min_length=5, max_length=400)
    confidence: float = Field(ge=0, le=1)


class GraphExtractionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concepts: list[ExtractedConcept] = Field(max_length=20)


def build_messages(source: dict) -> list[dict]:
    return [
        {"role": "system", "content": _PROMPT_PATH.read_text(encoding="utf-8")},
        {
            "role": "user",
            "content": wrap_untrusted(
                source_id=source["id"], kind=source.get("kind", "note"),
                text=source["content_text"],
            ),
        },
    ]


def extract_concepts(*, project_id: int, source: dict, job_id: int | None = None) -> StructuredRun:
    return run_structured(
        project_id=project_id,
        job_id=job_id,
        agent=AGENT,
        prompt_version=PROMPT_VERSION,
        messages=build_messages(source),
        schema=GraphExtractionOutput,
    )


def save_candidate_edges(
    db,
    *,
    project_id: int,
    source_id: int,
    source_text: str,
    output: GraphExtractionOutput,
) -> UpsertResult:
    """Persist LLM concepts and their links as candidates. There is no way here to write 'verified'."""
    nodes = edges = 0
    for concept in output.concepts:
        verified = verify_quote(source_text, concept.exact_quote)
        confidence = capped_confidence(concept.confidence, verified)
        node, created = upsert_node(
            db,
            project_id=project_id,
            node_type="concept",
            label=concept.label,
            canonical_key=concept_key(concept.label),
            metadata={
                "source_id": source_id,
                "quote_verified": verified,
                "confidence": confidence,
                "quote": concept.exact_quote[:400],
            },
        )
        nodes += int(created)
        if concept.related_to_entity_table is not None and concept.related_to_entity_id is not None:
            target = db.scalar(
                select(KnowledgeNode).where(
                    KnowledgeNode.project_id == project_id,
                    KnowledgeNode.entity_table == concept.related_to_entity_table,
                    KnowledgeNode.entity_id == concept.related_to_entity_id,
                )
            )
            relation_type = concept.relation_type
        else:
            # No concrete task/requirement/risk id was named: attach the candidate concept
            # to the source node it was extracted from so provenance stays connected.
            target = db.scalar(
                select(KnowledgeNode).where(
                    KnowledgeNode.project_id == project_id,
                    KnowledgeNode.entity_table == "sources",
                    KnowledgeNode.entity_id == source_id,
                )
            )
            relation_type = "RELATED_TO"
        if target is None:
            continue
        edges += int(
            upsert_edge(
                db,
                project_id=project_id,
                source=node,
                target=target,
                relation_type=relation_type,
                reason=f"LLM concept '{concept.label[:80]}' from source {source_id}",
                extraction_method="llm",
                confidence=confidence,
                verification_status="candidate",
                created_by=f"agent:{AGENT}",
                evidence_source_id=source_id,
                evidence_text=concept.exact_quote[:400],
            )
        )
    return UpsertResult(nodes_created=nodes, edges_created=edges)

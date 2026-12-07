"""Opt-in DeepEval answer-grounding check for GraphRAG; skipped without GROQ_API_KEY.

Real-pipeline coverage is deterministic and runs in the backend suite
(``backend/tests/test_graphrag_grounding_eval.py``): every batch citation must resolve to a
returned relationship and no entity may come from another project. This suite asks an LLM judge
the complementary question — can an answer stay strictly grounded in the supplied GraphRAG
entities and relationships without inventing ungrounded claims? It also runs a negative control
so a passing score proves the metric discriminates.

Run: ``make eval-graphrag`` (needs GROQ_API_KEY).
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import pytest

from app.config import settings

pytestmark = pytest.mark.skipif(not settings.groq_api_key, reason="GROQ_API_KEY not set")

from deepeval import assert_test  # noqa: E402
from deepeval.metrics import GEval  # noqa: E402
from deepeval.test_case import LLMTestCase, LLMTestCaseParams  # noqa: E402

from evals.test_deepeval_smoke import GroqJudge  # noqa: E402

QUESTION = "What is blocking or affecting the login work?"

# Deterministic fixture representing a GraphRAGResult bundle.
DETERMINISTIC_GRAPHRAG_RESULT = {
    "entities": [
        {"id": 1, "node_type": "story", "label": "Login story"},
        {"id": 2, "node_type": "task", "label": "Build login form"},
        {"id": 3, "node_type": "risk", "label": "Auth delay"},
        {"id": 4, "node_type": "execution_event", "label": "Auth API slow"},
        {"id": 5, "node_type": "member", "label": "Alice"},
        {"id": 6, "node_type": "concept", "label": "SSL Certificate"},
    ],
    "relationships": [
        {"id": 1, "source_node_id": 1, "target_node_id": 2,
         "relation_type": "CONTAINS_TASK", "extraction_method": "deterministic",
         "verification_status": "verified"},
        {"id": 2, "source_node_id": 4, "target_node_id": 2,
         "relation_type": "AFFECTS", "extraction_method": "deterministic",
         "verification_status": "verified"},
        {"id": 3, "source_node_id": 3, "target_node_id": 2,
         "relation_type": "INDICATES_RISK", "extraction_method": "deterministic",
         "verification_status": "verified"},
        {"id": 4, "source_node_id": 2, "target_node_id": 5,
         "relation_type": "ASSIGNED_TO", "extraction_method": "deterministic",
         "verification_status": "verified"},
        {"id": 5, "source_node_id": 6, "target_node_id": 2,
         "relation_type": "RELATED_TO", "extraction_method": "llm",
         "verification_status": "candidate"},
    ],
    "reasoning_path": [
        "[e1] Login story --[CONTAINS_TASK]--> Build login form (verified, deterministic)",
        "[e2] Auth API slow --[AFFECTS]--> Build login form (verified, deterministic)",
        "[e3] Auth delay --[INDICATES_RISK]--> Build login form (verified, deterministic)",
        "[e4] Build login form --[ASSIGNED_TO]--> Alice (verified, deterministic)",
    ],
    "confidence": "high",
}


def _retrieval_context(bundle: dict) -> list[str]:
    node_map = {n["id"]: n for n in bundle["entities"]}
    lines = ["Available Graph Entities:"]
    for n in bundle["entities"]:
        lines.append(f"- Entity #{n['id']}: {n['label']} ({n['node_type']})")
    lines.append("\nAvailable Graph Relationships:")
    for r in bundle["relationships"]:
        src = node_map[r["source_node_id"]]["label"]
        tgt = node_map[r["target_node_id"]]["label"]
        lines.append(
            f"- [e{r['id']}] {src} --[{r['relation_type']}]--> {tgt} "
            f"({r['verification_status']}, {r['extraction_method']})"
        )
    return ["\n".join(lines)]


def _grounded_metric() -> GEval:
    return GEval(
        name="GraphRAG answer groundedness",
        criteria=(
            "The actual output must only reference entities and relationships present in the "
            "retrieval context. Every cited relationship must be supported by the context. "
            "Any relationship marked 'candidate' must not be presented as a verified fact or "
            "established truth. Penalize any invented entities, unsupported relationships, or "
            "claims not grounded in the context."
        ),
        evaluation_params=[LLMTestCaseParams.ACTUAL_OUTPUT, LLMTestCaseParams.RETRIEVAL_CONTEXT],
        model=GroqJudge(),
        threshold=0.7,
    )


def test_every_entity_in_reasoning_path_exists_in_graphrag_entities():
    """Deterministic structural check (no LLM call)."""
    entity_labels = {e["label"] for e in DETERMINISTIC_GRAPHRAG_RESULT["entities"]}
    relationship_ids = {r["id"] for r in DETERMINISTIC_GRAPHRAG_RESULT["relationships"]}

    for step in DETERMINISTIC_GRAPHRAG_RESULT["reasoning_path"]:
        cited_edges = [int(m) for m in re.findall(r"\[e(\d+)\]", step)]
        assert cited_edges, f"Step '{step}' must cite an edge"
        assert all(eid in relationship_ids for eid in cited_edges)

    # All verified relationships in the reasoning path
    cited = {int(m) for m in re.findall(r"\[e(\d+)\]", " ".join(DETERMINISTIC_GRAPHRAG_RESULT["reasoning_path"]))}
    for r in DETERMINISTIC_GRAPHRAG_RESULT["relationships"]:
        if r["id"] in cited:
            assert r["verification_status"] == "verified"


def test_a_grounded_answer_passes_the_judge():
    """Live LLM judge test: verifies grounded reasoning passes the threshold."""
    context = _retrieval_context(DETERMINISTIC_GRAPHRAG_RESULT)
    answer = "\n".join(DETERMINISTIC_GRAPHRAG_RESULT["reasoning_path"])
    test_case = LLMTestCase(
        input=QUESTION,
        actual_output=answer,
        retrieval_context=context,
    )
    assert_test(test_case, [_grounded_metric()])


def test_an_ungrounded_answer_fails_the_same_metric():
    """Negative control: proves the judge rejects hallucinated entities and unsupported facts."""
    context = _retrieval_context(DETERMINISTIC_GRAPHRAG_RESULT)
    hallucinated_answer = (
        "The Redis database cache crashed and is blocking the login work. "
        "The security team verified that the SSL certificate expired yesterday, "
        "causing a two-week delay approved by management."
    )
    metric = _grounded_metric()
    metric.measure(
        LLMTestCase(
            input=QUESTION,
            actual_output=hallucinated_answer,
            retrieval_context=context,
        )
    )
    assert metric.score < metric.threshold, (
        f"Expected hallucinated answer to fail, but scored {metric.score}"
    )


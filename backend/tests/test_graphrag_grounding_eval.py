"""Phase 7 grounding check (deterministic replacement for a provider-backed GEval run).

The repository has no DeepEval suite and no configured provider key in CI, so the "answer
groundedness" metric is enforced structurally: every edge cited by a reasoning path or citation
must exist in the returned relationships, and every entity must belong to the requested project.
"""
from __future__ import annotations

import re

from app.db.models import Requirement, Source, Task, TaskDependency, UserStory
from app.db.session import SessionLocal
from app.services.graphrag import answer_from_graph
from app.services.knowledge_graph_builder import build_deterministic_graph
from helpers import make_project, pm_headers


def _graph():
    pid = make_project(pm_headers(), name="Grounding eval")["id"]
    with SessionLocal() as db:
        source = Source(project_id=pid, kind="note", title="Kickoff", phase="initial",
                       content_text="Patients book clinic appointments online.")
        db.add(source)
        db.flush()
        requirement = Requirement(project_id=pid, type="functional", text="Login module",
                                  source_id=source.id, status="approved", confidence=1.0)
        db.add(requirement)
        db.flush()
        story = UserStory(project_id=pid, requirement_id=requirement.id, text="User logs in",
                          review_status="approved", confidence=1.0)
        db.add(story)
        db.flush()
        first = Task(project_id=pid, story_id=story.id, title="Build login form",
                     review_status="approved", estimate_hours=8)
        second = Task(project_id=pid, story_id=story.id, title="Test login flow",
                      review_status="approved", estimate_hours=4)
        db.add_all([first, second])
        db.flush()
        db.add(TaskDependency(task_id=second.id, depends_on_task_id=first.id))
        db.commit()
    with SessionLocal() as db:
        build_deterministic_graph(db, pid)
        db.commit()
        return pid, answer_from_graph(db, project_id=pid, question="login task dependencies")


def test_every_cited_edge_exists_in_the_returned_bundle():
    pid, result = _graph()
    relationship_ids = {row["id"] for row in result.relationships}
    cited_edges = {int(match) for match in re.findall(r"\[e(\d+)\]", " ".join(result.reasoning_path))}
    assert cited_edges
    assert cited_edges <= relationship_ids

    for citation in result.citations:
        if citation["type"] == "edge":
            assert citation["id"] in relationship_ids
    assert all(entity["project_id"] == pid for entity in result.entities)
    assert result.confidence == "high"  # every edge came from a real FK


def test_an_answer_with_no_relationships_is_explicitly_low_confidence():
    pid = make_project(pm_headers(), name="Empty grounding")["id"]
    with SessionLocal() as db:
        result = answer_from_graph(db, project_id=pid, question="nothing matches this")
    assert result.entities == [] and result.reasoning_path == []
    assert result.confidence == "low" and result.grounded is False

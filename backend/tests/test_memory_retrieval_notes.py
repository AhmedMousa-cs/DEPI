"""M7: project notes search must read real project data and stay project-scoped."""
from __future__ import annotations

import inspect as pyinspect
from datetime import datetime, timedelta, timezone

from app.db import models
from app.db.models import Decision, ExecutionEvent, Source, User
from app.db.session import SessionLocal
from app.memory import retrieval
from app.memory.retrieval import search_project_notes
from tests.helpers import make_project, pm_headers
from sqlalchemy import select

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _project(name: str) -> int:
    return make_project(pm_headers(), name=name)["id"]


def test_source_content_is_searched_newest_first_and_results_are_clamped():
    pid = _project("Notes source")
    with SessionLocal() as db:
        db.add_all([
            Source(project_id=pid, kind="note", title="Older note", phase="initial",
                   content_text="An older blocker note.", created_at=BASE),
            Source(project_id=pid, kind="note", title="Newer note", phase="initial",
                   content_text="A newer blocker note.", created_at=BASE + timedelta(days=1)),
            Source(project_id=pid, kind="note", title="Unrelated", phase="initial",
                   content_text="Nothing to see here.", created_at=BASE + timedelta(days=2)),
        ])
        db.commit()

        rows = search_project_notes(db, pid, "blocker", limit=5)
        assert [row["title"] for row in rows] == ["Newer note", "Older note"]
        assert all(row["source"] == "Source" for row in rows)
        assert all("blocker" in row["snippet"].lower() for row in rows)

        assert len(search_project_notes(db, pid, "blocker", limit=1)) == 1


def test_snippets_are_case_insensitive_and_cover_multi_word_queries():
    pid = _project("Notes casing")
    with SessionLocal() as db:
        db.add(Source(
            project_id=pid, kind="note", title="Database Migration Plan", phase="initial",
            content_text="The DATABASE Migration is blocked by the vendor.", created_at=BASE,
        ))
        db.commit()

        rows = search_project_notes(db, pid, "database MIGRATION")
        assert len(rows) == 1
        snippet = rows[0]["snippet"]
        assert "DATABASE" in snippet and "Migration" in snippet

        by_title = search_project_notes(db, pid, "migration PLAN")
        assert [row["title"] for row in by_title] == ["Database Migration Plan"]


def test_execution_events_and_decisions_are_searched():
    pid = _project("Notes history")
    with SessionLocal() as db:
        pm_id = db.scalar(select(User.id).where(User.email == "pm@nexus.test"))
        db.add(ExecutionEvent(
            project_id=pid, raw_text="The payment gateway is down.",
            summary="Gateway outage", category="blocker", event_type="blocker",
            severity="high", confidence=1.0, created_by="pm@nexus.test", created_at=BASE,
        ))
        db.add(Decision(
            project_id=pid, subject_type="plan", subject_id=1, decision="approved",
            title="Vendor contract", reason="The vendor contract is the blocker.",
            decided_by=pm_id, decided_at=BASE + timedelta(days=1),
        ))
        db.add(Decision(
            project_id=pid, subject_type="plan", subject_id=2, decision="approved",
            title="Budget approved", reason=None,
            decided_by=pm_id, decided_at=BASE + timedelta(days=2),
        ))
        db.commit()

        events = search_project_notes(db, pid, "gateway")
        assert [row["source"] for row in events] == ["ExecutionEvent"]
        assert events[0]["title"] == "Gateway outage"
        assert "gateway" in events[0]["snippet"].lower()

        decisions = search_project_notes(db, pid, "vendor")
        assert [row["source"] for row in decisions] == ["Decision"]
        assert decisions[0]["title"] == "Vendor contract"
        assert "vendor" in decisions[0]["snippet"].lower()

        by_title_only = search_project_notes(db, pid, "budget")
        assert [row["title"] for row in by_title_only] == ["Budget approved"]
        assert "budget" in by_title_only[0]["snippet"].lower()


def test_search_never_returns_another_projects_notes():
    first = _project("Notes isolation A")
    second = _project("Notes isolation B")
    with SessionLocal() as db:
        db.add_all([
            Source(project_id=first, kind="note", title="A blocker", phase="initial",
                   content_text="sharedkeyword belongs to project A", created_at=BASE),
            Source(project_id=second, kind="note", title="B blocker", phase="initial",
                   content_text="sharedkeyword belongs to project B", created_at=BASE + timedelta(days=1)),
            ExecutionEvent(project_id=second, raw_text="sharedkeyword event", summary="B event",
                           created_by="pm@nexus.test", created_at=BASE),
        ])
        db.commit()

        rows = search_project_notes(db, first, "sharedkeyword", limit=10)
        assert [row["title"] for row in rows] == ["A blocker"]
        assert all("project B" not in row["snippet"] for row in rows)


def test_retrieval_no_longer_references_the_dead_project_note_model():
    assert not hasattr(models, "ProjectNote")
    assert "ProjectNote" not in pyinspect.getsource(retrieval)

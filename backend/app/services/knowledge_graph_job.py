"""Job handler for the knowledge graph rebuild (type ``knowledge_graph.rebuild``).

Two stages:
  1. deterministic rebuild from real FKs (always runs, no LLM);
  2. best-effort LLM concept extraction over NEW notes/transcripts since the last successful
     run, saved as ``candidate`` edges only.

The job is idempotent: re-running it never duplicates nodes/edges. Every source is processed in
its own transaction, so one bad source cannot discard the deterministic graph or the other
sources' candidates.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.agents import graph_extraction
from app.config import settings
from app.db.models import Job, KnowledgeExtractionRun, Source
from app.db.session import SessionLocal
from app.services.jobs import ACTIVE_STATUSES, JobContext, PermanentJobError, register
from app.services.knowledge_graph_builder import build_deterministic_graph

log = logging.getLogger("nexus.knowledge_graph_job")

JOB_TYPE = "knowledge_graph.rebuild"
LLM_SOURCE_KINDS: tuple[str, ...] = ("note", "transcript", "file")


def llm_available() -> bool:
    provider = (settings.llm_provider or "").lower()
    if provider == "groq":
        return bool(settings.groq_api_key)
    if provider == "anthropic":
        return bool(settings.anthropic_api_key)
    return provider == "ollama"


def enqueue_rebuild(db, *, project_id: int, trigger: str, created_by: int | None = None) -> Job | None:
    """Queue one rebuild per project. Returns None if a rebuild is already active."""
    active = db.scalar(
        select(Job.id).where(
            Job.project_id == project_id,
            Job.type == JOB_TYPE,
            Job.status.in_(ACTIVE_STATUSES),
        )
    )
    if active is not None:
        return None
    job = Job(project_id=project_id, type=JOB_TYPE, params={"trigger": trigger[:40]},
              created_by=created_by)
    db.add(job)
    db.flush()
    return job


def safe_enqueue_rebuild(db, *, project_id: int, trigger: str, created_by: int | None = None) -> Job | None:
    """Best-effort side effect: a savepoint means a failure can never poison the caller's transaction."""
    try:
        with db.begin_nested():
            return enqueue_rebuild(db, project_id=project_id, trigger=trigger, created_by=created_by)
    except Exception:  # noqa: BLE001 - a graph rebuild must never fail the parent request
        log.warning("could not enqueue knowledge graph rebuild for project %s", project_id, exc_info=True)
        return None


def _start_run(project_id: int, trigger: str) -> int:
    with SessionLocal() as db:
        run = KnowledgeExtractionRun(project_id=project_id, trigger=trigger[:40], status="running")
        db.add(run)
        db.commit()
        db.refresh(run)
        return run.id


def _finish_run(run_id: int, *, status: str, nodes: int = 0, edges: int = 0,
                error: str | None = None) -> None:
    with SessionLocal() as db:
        run = db.get(KnowledgeExtractionRun, run_id)
        if run is None:
            return
        run.status = status
        run.nodes_created = nodes
        run.edges_created = edges
        run.error = error[:2000] if error else None
        run.finished_at = datetime.now(timezone.utc)
        db.commit()


def _sources_to_extract(db, project_id: int) -> list[dict]:
    last_done = db.scalar(
        select(func.max(KnowledgeExtractionRun.finished_at)).where(
            KnowledgeExtractionRun.project_id == project_id,
            KnowledgeExtractionRun.status == "done",
        )
    )
    stmt = (
        select(Source)
        .where(Source.project_id == project_id, Source.kind.in_(LLM_SOURCE_KINDS))
        .order_by(Source.id)
    )
    if last_done is not None:
        stmt = stmt.where(Source.created_at >= last_done)
    return [
        {"id": s.id, "kind": s.kind, "content_text": s.content_text or ""}
        for s in db.scalars(stmt)
        if (s.content_text or "").strip()
    ]


def run_knowledge_graph_rebuild_stage(ctx: JobContext, params: dict) -> str:
    with SessionLocal() as db:
        job = db.get(Job, ctx.job_id)
        if job is None:
            raise PermanentJobError("job not found")
        project_id = job.project_id

    trigger = str(params.get("trigger") or "manual")
    run_id = _start_run(project_id, trigger)
    nodes = edges = 0
    try:
        with SessionLocal() as db:
            base = build_deterministic_graph(db, project_id)
            db.commit()
        nodes, edges = base.nodes_created, base.edges_created
        ctx.heartbeat(progress=40)

        if params.get("llm", True) and llm_available():
            with SessionLocal() as db:
                sources = _sources_to_extract(db, project_id)
            for index, source in enumerate(sources, start=1):
                ctx.check_deadline()
                try:
                    run = graph_extraction.extract_concepts(
                        project_id=project_id, source=source, job_id=ctx.job_id
                    )
                    with SessionLocal() as db:
                        result = graph_extraction.save_candidate_edges(
                            db,
                            project_id=project_id,
                            source_id=source["id"],
                            source_text=source["content_text"],
                            output=run.parsed,
                        )
                        db.commit()
                    nodes += result.nodes_created
                    edges += result.edges_created
                except Exception:  # noqa: BLE001 - one bad source must not lose the rest
                    log.exception("concept extraction failed for source %s", source["id"])
                ctx.heartbeat(progress=40 + (55 * index // max(1, len(sources))))

        _finish_run(run_id, status="done", nodes=nodes, edges=edges)
        ctx.heartbeat(progress=100)
        return f"graph:nodes={nodes};edges={edges}"[:255]
    except Exception as exc:  # noqa: BLE001 - record the failure, then let the queue retry policy decide
        _finish_run(run_id, status="failed", nodes=nodes, edges=edges,
                    error=f"{type(exc).__name__}: {exc}")
        raise


@register(JOB_TYPE)
def run_knowledge_graph_rebuild(ctx: JobContext, params: dict) -> str:
    return run_knowledge_graph_rebuild_stage(ctx, params)

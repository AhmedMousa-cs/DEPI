"""Unified project workflow graph. Business records remain the source of truth."""
from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import func, select, update

from app.audit import write_audit
from app.db.models import AuditLog, PlanVersion, Project, Requirement, StaleMarker, Task, UserStory
from app.db.session import SessionLocal
from app.services import plan_approval
from app.services.agent1_job import run_agent1_extract_stage
from app.services.agent2_job import run_agent2_plan_stage
from app.services.agent3_job import run_agent3_schedule_stage
from app.services.agent4_job import run_agent4_review_stage
from app.services.jobs import JobContext, JobNotWaiting, ParkedJob, PermanentJobError
from app.services.plan_versions import (
    current_approved,
    current_draft,
    create_draft_version,
    diff_snapshots,
    get_version,
)
from app.services.scope import requirement_counts
from app.orchestrator.unified_state import ORCHESTRATOR_GRAPH_VERSION, OrchestratorState


def _requirement_fingerprint(project_id: int) -> tuple[tuple[Any, ...], ...]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(Requirement)
            .where(Requirement.project_id == project_id)
            .order_by(Requirement.id)
        ).all()
        return tuple(
            (r.id, r.type, r.text, r.source_id, r.quote, r.status, r.locked_by_pm)
            for r in rows
        )


def _gate_interrupt(snapshot) -> dict | None:
    for task in getattr(snapshot, "tasks", ()) or ():
        for item in getattr(task, "interrupts", ()) or ():
            return getattr(item, "value", None) or {}
    return None


def _requirements_approved(db, project_id: int) -> bool:
    counts = requirement_counts(db, project_id)
    return counts["draft"] == 0 and counts["approved"] > 0


def _planning_review_state(db, project_id: int) -> tuple[int, int, int]:
    draft_stories = db.scalar(
        select(func.count()).select_from(UserStory).where(
            UserStory.project_id == project_id, UserStory.review_status == "draft"
        )
    ) or 0
    draft_tasks = db.scalar(
        select(func.count()).select_from(Task).where(
            Task.project_id == project_id, Task.review_status == "draft"
        )
    ) or 0
    approved_tasks = db.scalar(
        select(func.count()).select_from(Task).where(
            Task.project_id == project_id, Task.review_status == "approved"
        )
    ) or 0
    return draft_stories, draft_tasks, approved_tasks


def build_orchestrator_graph(ctx: JobContext, params: dict | None = None) -> StateGraph:
    """Build one graph bound to the active job context and reusable agent stages."""
    job_params = dict(params or {})

    def route_entry(state: OrchestratorState) -> dict:
        return {"stage": state.get("start_stage") or "extraction"}

    def extraction(state: OrchestratorState) -> dict:
        ctx.begin_stage("extraction")
        before = _requirement_fingerprint(state["project_id"])
        stage_params = dict(job_params)
        run_agent1_extract_stage(
            ctx,
            stage_params,
            open_scope_gate=False,
            analyze_coverage=bool(stage_params.get("analyze_coverage", True)),
        )
        after = _requirement_fingerprint(state["project_id"])
        return {"stage": "extraction", "requirements_changed": before != after}

    def after_extraction(state: OrchestratorState) -> str:
        if state.get("mode") == "rebuild" and not state.get("requirements_changed"):
            return "planning"
        return "scope_open"

    def scope_open(state: OrchestratorState) -> dict:
        ctx.begin_stage("scope_gate")
        project_id = state["project_id"]
        with SessionLocal() as db:
            project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
            if project is None:
                raise PermanentJobError("project not found")
            if project.status == "closed":
                raise PermanentJobError("project is closed")
            if project.status not in ("setup", "planning", "scope_review", "active"):
                raise PermanentJobError(f"scope review is not allowed while project is '{project.status}'")
            counts = requirement_counts(db, project_id)
            # A rebuild of an active project must not unpublish or pause its approved plan.
            if project.status != "active" and project.status != "scope_review":
                before = project.status
                project.status = "scope_review"
                write_audit(
                    db, "system:orchestrator", "scope.gate_opened", "project", project_id,
                    before={"status": before}, after={"status": "scope_review", **counts,
                                                      "run_id": state["run_id"]},
                )
            db.commit()
        return {
            "stage": "scope_gate",
            "gate_id": f"{state['run_id']}:{state['cycle']}:scope",
        }

    def scope_wait(state: OrchestratorState) -> dict:
        interrupt({
            "kind": "scope_approval",
            "project_id": state["project_id"],
            "run_id": state["run_id"],
            "gate_id": state.get("gate_id"),
        })
        with SessionLocal() as db:
            project = db.get(Project, state["project_id"])
            if project is None or project.status not in ("planning", "active"):
                raise PermanentJobError("scope decision is not recorded in the database")
            if not _requirements_approved(db, state["project_id"]):
                raise PermanentJobError("scope review is incomplete or has no approved requirements")
            accepted = db.scalar(
                select(AuditLog.id).where(
                    AuditLog.action == "orchestrator.scope_approved",
                    AuditLog.entity_type == "project",
                    AuditLog.entity_id == str(state["project_id"]),
                    AuditLog.after["run_id"].as_string() == state["run_id"],
                ).limit(1)
            )
            if accepted is None:
                raise PermanentJobError("scope approval audit record is missing")
        return {"stage": "scope_gate", "gate_id": None}

    def planning(state: OrchestratorState) -> dict:
        ctx.begin_stage("planning")
        run_agent2_plan_stage(ctx, job_params)
        return {"stage": "planning"}

    def planning_review_open(state: OrchestratorState) -> dict:
        gate_id = f"{state['run_id']}:{state['cycle']}:planning_review"
        with SessionLocal() as db:
            draft_stories, draft_tasks, approved_tasks = _planning_review_state(db, state["project_id"])
        if not draft_stories and not draft_tasks:
            if approved_tasks == 0:
                raise PermanentJobError("PM review left no approved tasks for scheduling")
            return {"stage": "planning_review", "needs_review": False, "gate_id": None}
        return {"stage": "planning_review", "needs_review": True, "gate_id": gate_id}

    def after_planning_review_open(state: OrchestratorState) -> str:
        return "planning_review_wait" if state.get("needs_review") else "scheduling"

    def planning_review_wait(state: OrchestratorState) -> dict:
        if not (ctx.resume_payload and ctx.current_stage == "planning_review"):
            ctx.begin_stage("planning_review")
        interrupt({
            "kind": "planning_review",
            "project_id": state["project_id"],
            "run_id": state["run_id"],
            "gate_id": state["gate_id"],
        })
        with SessionLocal() as db:
            draft_stories, draft_tasks, approved_tasks = _planning_review_state(db, state["project_id"])
        if draft_stories or draft_tasks or approved_tasks == 0:
            raise PermanentJobError("story and task review is not complete")
        return {"stage": "planning_review", "needs_review": False, "gate_id": None}

    def scheduling(state: OrchestratorState) -> dict:
        ctx.begin_stage("scheduling")
        origin_key = f"orch:{state['run_id']}:{state['cycle']}:scheduling"
        stage_params = dict(job_params)
        stage_params["origin_key"] = origin_key
        try:
            run_agent3_schedule_stage(ctx, stage_params, enqueue_agent4_review=False)
        except ValueError as exc:
            raise PermanentJobError(str(exc)) from None
        with SessionLocal() as db:
            pv = db.scalar(
                select(PlanVersion).where(
                    PlanVersion.project_id == state["project_id"], PlanVersion.origin_key == origin_key
                )
            )
            if pv is None:
                raise PermanentJobError("Agent 3 completed without creating the orchestration plan version")
            version_id = pv.id
        return {"stage": "scheduling", "plan_version_id": version_id}

    def risk(state: OrchestratorState) -> dict:
        ctx.begin_stage("risk")
        with SessionLocal() as db:
            version_id = state.get("plan_version_id")
            if version_id is None and state.get("mode") == "rebuild":
                approved = current_approved(db, state["project_id"])
                if approved is None:
                    raise PermanentJobError("an approved plan is required to rebuild from risk")
                origin_key = f"orch:{state['run_id']}:{state['cycle']}:risk-baseline"
                pv = db.scalar(select(PlanVersion).where(
                    PlanVersion.project_id == state["project_id"], PlanVersion.origin_key == origin_key
                ))
                if pv is None:
                    pv = create_draft_version(
                        db, project_id=state["project_id"], snapshot=approved.snapshot,
                        created_by="orchestrator", origin_key=origin_key,
                    )
                    pv.base_version = approved.version
                    pv.diff_from_prev = diff_snapshots(approved.snapshot, approved.snapshot)
                db.commit()
                version_id = pv.id
            pv = db.get(PlanVersion, version_id)
            if pv is None or pv.project_id != state["project_id"]:
                raise PermanentJobError("orchestrator plan version not found")
            version = pv.version
        stage_params = {**job_params, "version": version}
        run_agent4_review_stage(ctx, stage_params, open_plan_gate=False)
        return {"stage": "risk", "plan_version_id": version_id}

    def plan_open(state: OrchestratorState) -> dict:
        ctx.begin_stage("plan_gate")
        project_id, version_id = state["project_id"], state.get("plan_version_id")
        with SessionLocal() as db:
            project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
            pv = db.get(PlanVersion, version_id)
            if project is None or pv is None or pv.project_id != project_id or pv.status != "draft":
                raise PermanentJobError("a reviewed draft plan is required before opening the plan gate")
            if not (pv.snapshot or {}).get("review"):
                raise PermanentJobError("Agent 4 has not reviewed this draft plan")
            if project.status == "closed":
                raise PermanentJobError("project is closed")
            if project.status != "plan_review":
                before = project.status
                project.status = "plan_review"
                write_audit(
                    db, "system:orchestrator", "plan.gate_opened", "plan_version", pv.id,
                    before={"project_status": before}, after={"project_status": "plan_review",
                                                               "version": pv.version,
                                                               "run_id": state["run_id"]},
                )
            db.commit()
        return {"stage": "plan_gate", "gate_id": f"{state['run_id']}:{state['cycle']}:plan",
                }

    def plan_wait(state: OrchestratorState) -> dict:
        with SessionLocal() as db:
            pv = db.get(PlanVersion, state.get("plan_version_id"))
            if pv is None or pv.project_id != state["project_id"]:
                raise PermanentJobError("plan version not found")
            warnings, warnings_token = plan_approval.approval_warnings(pv)
            summary = {
                "version": pv.version,
                "verdict": (pv.snapshot.get("review") or {}).get("verdict"),
                "risks": pv.snapshot.get("risks", []),
                "project_end": (pv.snapshot.get("schedule") or {}).get("project_end"),
                "warnings": warnings,
                "warnings_token": warnings_token,
            }
        interrupt({
            "kind": "plan_approval",
            "project_id": state["project_id"],
            "plan_version_id": state["plan_version_id"],
            "run_id": state["run_id"],
            "gate_id": state.get("gate_id"),
            "summary": summary,
        })
        with SessionLocal() as db:
            pv = db.get(PlanVersion, state.get("plan_version_id"))
            if pv is None or pv.project_id != state["project_id"]:
                raise PermanentJobError("plan decision is not recorded in the database")
            if pv.status == "approved":
                outcome = "approved"
            elif pv.status == "rejected":
                outcome = "plan_rejected"
            else:
                raise PermanentJobError("plan decision is not recorded in the database")
        return {"stage": "plan_gate", "outcome": outcome, "gate_id": None}

    def finalize(state: OrchestratorState) -> dict:
        ctx.begin_stage("finalize")
        if state.get("outcome") == "approved" and state.get("stale_marker_max_id") is not None:
            with SessionLocal() as db:
                db.execute(
                    update(StaleMarker)
                    .where(
                        StaleMarker.project_id == state["project_id"],
                        StaleMarker.id <= state["stale_marker_max_id"],
                        StaleMarker.resolved_at.is_(None),
                    )
                    .values(resolved_at=func.now(), resolved_by_run=state["run_id"])
                )
                db.commit()
        return {"stage": "finalize"}

    graph = StateGraph(OrchestratorState)
    for name, node in (
        ("route_entry", route_entry),
        ("extraction", extraction),
        ("scope_open", scope_open),
        ("scope_wait", scope_wait),
        ("planning", planning),
        ("planning_review_open", planning_review_open),
        ("planning_review_wait", planning_review_wait),
        ("scheduling", scheduling),
        ("risk", risk),
        ("plan_open", plan_open),
        ("plan_wait", plan_wait),
        ("finalize", finalize),
    ):
        graph.add_node(name, node)
    graph.add_edge(START, "route_entry")
    graph.add_conditional_edges("route_entry", lambda s: s["stage"], {
        "extraction": "extraction", "scope_gate": "scope_open", "planning": "planning",
        "planning_review": "planning_review_open", "scheduling": "scheduling", "risk": "risk",
        "plan_gate": "plan_open",
    })
    graph.add_conditional_edges("extraction", after_extraction,
                                {"scope_open": "scope_open", "planning": "planning"})
    graph.add_edge("scope_open", "scope_wait")
    graph.add_edge("scope_wait", "planning")
    graph.add_edge("planning", "planning_review_open")
    graph.add_conditional_edges("planning_review_open", after_planning_review_open,
                                {"planning_review_wait": "planning_review_wait", "scheduling": "scheduling"})
    graph.add_edge("planning_review_wait", "scheduling")
    graph.add_edge("scheduling", "risk")
    graph.add_edge("risk", "plan_open")
    graph.add_edge("plan_open", "plan_wait")
    graph.add_edge("plan_wait", "finalize")
    graph.add_edge("finalize", END)
    return graph


class OrchestratorRunner:
    """Restartable graph runner using the project's persistent PostgresSaver thread."""

    def __init__(self, checkpointer: Any, ctx: JobContext, params: dict, *, thread_id: str | None = None):
        self.ctx = ctx
        self.params = dict(params)
        self._graph = build_orchestrator_graph(ctx, params).compile(checkpointer=checkpointer)
        self._thread_id = thread_id

    def _config(self, project_id: int) -> dict:
        return {"configurable": {"thread_id": self._thread_id or f"project:{project_id}"},
                "metadata": {"project_id": project_id, "graph_version": ORCHESTRATOR_GRAPH_VERSION}}

    def status(self, project_id: int) -> dict:
        snapshot = self._graph.get_state(self._config(project_id))
        values = dict(snapshot.values or {})
        pending = _gate_interrupt(snapshot)
        return {
            "thread_id": self._thread_id or f"project:{project_id}",
            "state": "waiting_for_pm" if pending is not None else (
                "completed" if values and not snapshot.next else "not_started"
            ),
            "run_id": values.get("run_id"),
            "interrupt": pending,
            "values": values,
        }

    def _initial(self, project_id: int, previous: dict) -> OrchestratorState:
        return {
            "graph_version": ORCHESTRATOR_GRAPH_VERSION,
            "project_id": project_id,
            "run_id": self.params["run_id"],
            "mode": self.params.get("mode", "initial"),
            "start_stage": self.params.get("start_stage", "extraction"),
            "stage": "route_entry",
            "cycle": int(previous.get("cycle") or 0) + 1,
            "plan_version_id": None,
            "gate_id": None,
            "stale_marker_max_id": self.params.get("stale_marker_max_id"),
            "outcome": None,
        }

    def run(self) -> str | ParkedJob:
        project_id = int(self.params["project_id"])
        config = self._config(project_id)
        snapshot = self._graph.get_state(config)
        values = dict(snapshot.values or {})
        run_id = self.params["run_id"]

        if values.get("graph_version") == "spike-1" and values.get("run_id") != run_id:
            raise PermanentJobError("the legacy spike checkpoint must be renamed before orchestration starts")

        if values.get("run_id") != run_id:
            invocation = self._initial(project_id, values)
        elif _gate_interrupt(snapshot):
            if self.ctx.resume_payload is None:
                gate = values.get("gate_id") or "unknown"
                return ParkedJob(f"waiting_for_pm:{gate}")
            if self.ctx.resume_payload.get("gate_id") not in (None, values.get("gate_id")):
                raise JobNotWaiting("resume decision does not match the graph's waiting gate")
            invocation = Command(resume=self.ctx.resume_payload)
        elif snapshot.next:
            invocation = None
        else:
            return values.get("outcome", "complete") or "complete"

        self._graph.invoke(invocation, config)
        updated = self._graph.get_state(config)
        pending = _gate_interrupt(updated)
        if pending is not None:
            gate = pending.get("gate_id") or "unknown"
            return ParkedJob(f"waiting_for_pm:{gate}")
        latest = dict(updated.values or {})
        if updated.next:
            raise RuntimeError(f"orchestrator stopped unexpectedly before completion: {updated.next}")
        return latest.get("outcome", "complete") or "complete"

"""Job handler: Agent 4 reviews the current DRAFT plan version (risks + verdict), draft-only."""
from __future__ import annotations

import logging
import inspect

from app.agents import agent4_plan
from app.audit import write_audit
from app.db.models import Job, PlanVersion
from app.db.session import SessionLocal
from app.services.jobs import JobContext, PermanentJobError, register
from app.services.plan_versions import current_draft, get_version
from app.memory import search_project_notes

log = logging.getLogger("nexus.agent4_job")


@register("agent4.review")
def run_agent4_review(ctx: JobContext, params: dict) -> str:
    with SessionLocal() as db:
        job = db.get(Job, ctx.job_id)
        if job is None:
            raise PermanentJobError("job not found")
        project_id = job.project_id
        if params.get("version") is not None:
            pv = get_version(db, project_id, int(params["version"]))
        else:
            pv = current_draft(db, project_id)
        if pv is None:
            raise PermanentJobError("No draft plan to review: build the plan first.")
        if pv.status != "draft":
            raise PermanentJobError(f"Plan version {pv.version} is '{pv.status}'; only a draft can be reviewed.")
        plan_version_id, version = pv.id, pv.version
        
        notes = search_project_notes(db, project_id, "blocker risk delay")
        memory_context = "\n".join([f"- [{n['source']}] {n['title']}: {n['snippet']}" for n in notes]) if notes else ""
    ctx.heartbeat(progress=10)

    sig = inspect.signature(agent4_plan.run_agent4)
    run_kwargs = {
        "project_id": project_id,
        "plan_version_id": plan_version_id,
        "job_id": ctx.job_id,
        "rules_only": bool(params.get("rules_only")),
    }
    if memory_context:
        for p_name in ["memory_context", "memory_notes", "prompt_context", "extra_context", "notes", "context"]:
            if p_name in sig.parameters:
                run_kwargs[p_name] = memory_context
                break
        else:
            if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                run_kwargs["memory_context"] = memory_context

    result = agent4_plan.run_agent4(**run_kwargs)
    ctx.heartbeat(progress=85)
    with SessionLocal() as db:
        write_audit(db, f"agent:{agent4_plan.AGENT}", "agent4.review_completed", "plan_version", plan_version_id,
                    after={"job_id": ctx.job_id, "version": version, "verdict": result.verdict,
                           "source": result.review_source, "agent_risks": result.agent_risks_saved,
                           "rule_risks": result.rule_risks_saved, "stopped": result.stopped_reason,
                           "tool_calls": len(result.tool_calls)})
        db.commit()
    after_review(project_id, version)
    ctx.heartbeat(progress=100)
    return (f"version:{version};verdict:{result.verdict};risks:{result.agent_risks_saved + result.rule_risks_saved}"
            )[:255]


def after_review(project_id: int, version: int) -> None:
    """Open the PM approval gate for the reviewed draft. A failure here must not fail the review."""
    try:
        from app.orchestrator.checkpoints import postgres_checkpointer
        from app.orchestrator.plan_gate import PlanGate

        with postgres_checkpointer() as saver:
            PlanGate(saver).open(project_id, version)
    except Exception:  # noqa: BLE001
        log.exception("could not open the plan gate for project %s v%s", project_id, version)

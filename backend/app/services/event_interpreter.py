"""LLM Event Interpreter service with deterministic fallback and agent run tracking."""
import logging
import re
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.audit import write_audit
from app.db.models import AgentRun, ExecutionEvent, Task
from app.llm.errors import LLMConfigurationError, LLMProviderError, StructuredValidationError
from app.llm.factory import get_llm_model
from app.llm.structured import structured_call
from app.schemas.events import ExecutionEventInterpretation

log = logging.getLogger("nexus.events")


def _deterministic_fallback(raw_text: str, project_id: int, db: Session) -> ExecutionEventInterpretation:
    text_lower = raw_text.lower()
    category = "general"
    if any(k in text_lower for k in ("delay", "late", "behind", "postpone", "slip")):
        category = "delay"
    elif any(k in text_lower for k in ("block", "stuck", "wait", "impediment", "stopped")):
        category = "blocker"
    elif any(k in text_lower for k in ("extra", "scope", "add", "new feature", "additional")):
        category = "scope_addition"
    elif any(k in text_lower for k in ("sick", "leave", "resource", "capacity", "overload", "absent", "vacation")):
        category = "resource"

    event_type = "progress"
    if any(k in text_lower for k in ("block", "stuck", "wait", "impediment", "stopped", "blocker")):
        event_type = "blocker_note"
    elif any(k in text_lower for k in ("complete", "done", "finish", "claim", "completed")):
        event_type = "completion_claim"
    severity = "low"
    if any(k in text_lower for k in ("critical", "urgent", "sev1", "emergency", "fatal")):
        severity = "critical"
    elif any(k in text_lower for k in ("major", "serious", "severe", "blocked")):
        severity = "high"
    elif any(k in text_lower for k in ("moderate", "delay", "slow", "behind")):
        severity = "medium"

    summary = raw_text.strip().split("\n")[0][:250]
    if len(summary) < 3:
        summary = "Execution event log"

    suggested_action = "Review schedule impact and consult with team lead."
    if category == "delay":
        suggested_action = "Assess downstream dependent tasks and consider adjusting task end date."
    elif category == "blocker":
        suggested_action = "Unblock the dependent resource or escalate to Project Manager."
    elif category == "scope_addition":
        suggested_action = "Create a formal change request if scope is expanding."
    elif category == "resource":
        suggested_action = "Reallocate tasks or adjust capacity for the window."

    target_task_id = None
    match = re.search(r'(?:task\s*#?|#)(\d+)', text_lower)
    if match:
        tid = int(match.group(1))
        task = db.get(Task, tid)
        if task and task.project_id == project_id:
            target_task_id = tid

    milestone_id = None
    m_match = re.search(r'milestone\s*#?(\d+)', text_lower)
    if m_match:
        milestone_id = int(m_match.group(1))

    confidence = 0.85 if target_task_id else 0.7
    evidence = [raw_text.strip()]

    return ExecutionEventInterpretation(
        summary=summary,
        category=category,
        event_type=event_type,
        severity=severity,
        confidence=confidence,
        evidence=evidence,
        suggested_action=suggested_action,
        target_task_id=target_task_id,
        milestone_id=milestone_id,
    )


def interpret_execution_event(
    db: Session, *, project_id: int, raw_text: str, user
) -> ExecutionEvent:
    system_prompt = (
        "You are an expert project management AI assistant. "
        "Analyze the provided execution event log. "
        "Extract a concise summary (max 255 chars), category "
        "(delay, blocker, scope_addition, resource, or general), event_type "
        "(blocker_note, progress, or completion_claim), severity "
        "(low, medium, high, or critical), confidence (float between 0 and 1), evidence (text or list), "
        "suggested action, referenced task id, and referenced milestone id."
    )
    user_prompt = f"Project ID: {project_id}\nExecution Log:\n{raw_text}"
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    interpretation = None
    run_id = None
    model_name = "llama-3.3-70b-versatile"

    try:
        model = get_llm_model()
        model_name = getattr(model, "model", model_name)
        agent_run = AgentRun(
            project_id=project_id,
            agent="event_interpreter",
            model=model_name,
            prompt_version="v1",
            status="running",
        )
        db.add(agent_run)
        db.flush()
        run_id = agent_run.id

        res = structured_call(
            model=model,
            messages=messages,
            schema=ExecutionEventInterpretation,
            max_attempts=2,
        )
        interpretation = res.value

        agent_run.status = "completed"
        agent_run.input_tokens = res.usage.input_tokens
        agent_run.output_tokens = res.usage.output_tokens
        agent_run.total_tokens = res.usage.total_tokens
        agent_run.cost_usd = res.usage.estimated_cost_usd
        agent_run.finished_at = datetime.now(timezone.utc)
        db.flush()

    except (LLMConfigurationError, LLMProviderError, StructuredValidationError, Exception) as exc:
        log.warning("LLM event interpretation failed (%s), using fallback.", exc)
        if run_id:
            if run_row := db.get(AgentRun, run_id):
                run_row.status = "failed"
                run_row.error = str(exc)
                db.flush()
        interpretation = _deterministic_fallback(raw_text, project_id, db)

    if interpretation.target_task_id:
        t = db.get(Task, interpretation.target_task_id)
        if not t or t.project_id != project_id:
            interpretation.target_task_id = None

    event = ExecutionEvent(
        project_id=project_id,
        raw_text=raw_text,
        summary=interpretation.summary,
        category=interpretation.category,
        event_type=interpretation.event_type,
        severity=interpretation.severity,
        confidence=interpretation.confidence,
        evidence=interpretation.evidence,
        suggested_action=interpretation.suggested_action,
        target_task_id=interpretation.target_task_id,
        milestone_id=interpretation.milestone_id,
        created_by=user.email,
        run_id=run_id,
    )
    db.add(event)
    db.flush()

    if event.event_type == "blocker_note" or event.category == "blocker":
        if event.target_task_id:
            task = db.get(Task, event.target_task_id)
            if task and task.project_id == project_id:
                task.status = "blocked"
                db.flush()

    write_audit(
        db,
        actor=user.email,
        action="execution_event.created",
        entity_type="execution_event",
        entity_id=event.id,
        after={
            "summary": event.summary,
            "category": event.category,
            "event_type": event.event_type,
            "severity": event.severity,
            "confidence": event.confidence,
            "target_task_id": event.target_task_id,
            "milestone_id": event.milestone_id,
        },
    )
    return event

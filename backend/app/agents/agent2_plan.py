"""Agent 2: turn APPROVED requirements into draft user stories and tasks.

The agent never touches the database. It only returns a typed PlanningOutput; the job handler is
the single writer (through save_draft_plan). Only approved requirements are passed in.

The professional edition (v2) adds three things:
- project context: the brief, the transcript and the PM's scope-review comments, so stories use the
  client's own wording and respect decisions already made;
- a self-correction loop: deterministic checks (plan_checks.py) run on the agent's own output and
  any HARD issue is fed back to the model before the plan is handed over;
- richer output: execution order, critical path and a rationale per task.
"""
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from app.agents.plan_checks import plan_issues
from app.config import settings
from app.llm.structured import structured_call
from app.llm.runner import StructuredRun, run_structured, estimate_input_tokens
from app.llm.usage import unwrap_parsed
from app.schemas.planning import PlanningOutput
from pydantic import BaseModel
from app.services.injection_guard import detect_injection, wrap_untrusted

log = logging.getLogger("nexus.agent2")

PROMPT_VERSION = "agent2_plan_v2"
_PROMPT_PATH = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"

# Self-correction: passes x attempts-per-pass is the worst-case number of model calls, and that
# product is also what the budget layer reserves for (see run_structured).
MAX_PASSES = 3
ATTEMPTS_PER_PASS = 2

# Context caps, so one planning job can never blow the per-job token budget (2 chars/token, worst case).
MAX_BRIEF_CHARS = 2500
MAX_TRANSCRIPT_CHARS = 3000
MAX_DECISIONS_CHARS = 1000


class PlanQualityError(ValueError):
    """Agent 2 could not produce a plan that passes its deterministic checks."""

    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__("plan failed the deterministic quality checks: " + "; ".join(issues))


@dataclass(frozen=True)
class PlanningContext:
    """Background the PM already knows. All of it is untrusted data for the agent."""

    brief: str | None = None
    transcript: str | None = None
    pm_decisions: tuple[str, ...] = field(default=())


@dataclass(frozen=True)
class PlanRun:
    """The agent run plus the polish issues that survived self-correction.

    HARD issues never appear here: they raise PlanQualityError and fail the run, so a plan that
    cannot be executed is never handed to the database or the PM.
    """

    parsed: PlanningOutput
    run_id: int | None
    soft_issues: list[str] = field(default_factory=list)


def injection_flags(requirements: list[dict]) -> dict[int, list[str]]:
    """requirement id -> instruction-like patterns found in its approved text."""
    found = {int(r["id"]): detect_injection(r["text"]) for r in requirements}
    return {rid: flags for rid, flags in found.items() if flags}


def context_flags(context: PlanningContext | None) -> dict[str, list[str]]:
    """instruction-like patterns found in the optional project context."""
    if context is None:
        return {}
    texts = {
        "brief": context.brief or "",
        "transcript": context.transcript or "",
        "pm_decisions": "\n".join(context.pm_decisions),
    }
    return {name: flags for name, flags in ((k, detect_injection(v)) for k, v in texts.items() if v) if flags}


def context_blocks(context: PlanningContext | None) -> list[str]:
    """The optional background as wrapped, size-capped untrusted blocks."""
    if context is None:
        return []
    parts: list[str] = []
    if context.brief:
        parts.append(wrap_untrusted(source_id=0, kind="project_brief", text=context.brief[:MAX_BRIEF_CHARS]))
    if context.transcript:
        parts.append(
            wrap_untrusted(source_id=0, kind="meeting_transcript", text=context.transcript[:MAX_TRANSCRIPT_CHARS])
        )
    if context.pm_decisions:
        joined = "\n".join(f"- {d}" for d in context.pm_decisions)[:MAX_DECISIONS_CHARS]
        parts.append(wrap_untrusted(source_id=0, kind="pm_scope_review_comments", text=joined))
    return parts


def build_messages(requirements: list[dict], context: PlanningContext | None = None) -> list[dict]:
    blocks = [
        wrap_untrusted(
            source_id=int(r["id"]),
            kind=f"approved_requirement:{r.get('type', 'unknown')}",
            text=json.dumps(
                {"id": r["id"], "type": r["type"], "priority": r.get("priority"), "text": r["text"]},
                ensure_ascii=False,
            ),
        )
        for r in requirements
    ]
    context_part = context_blocks(context)
    intro = (
        "Approved requirements and project context (untrusted data). Create stories and tasks for "
        "them using the rules in the system prompt. The context explains the client's situation and "
        "the decisions the PM already made; the requirements are the only work you may plan. Return "
        "only the JSON object."
    )
    user = "\n\n".join([*context_part, *blocks])
    return [
        {"role": "system", "content": _PROMPT_PATH.read_text(encoding="utf-8")},
        {"role": "user", "content": intro + "\n\n" + user},
    ]


def _feedback(hard: list[str], soft: list[str]) -> str:
    lines = [f"- {i}" for i in (*hard, *soft)]
    return (
        "Your plan failed these deterministic checks:\n"
        + "\n".join(lines)
        + "\nThe first issues are blocking and must be fixed. Fix all of them and return the "
        "complete corrected JSON object in the same schema, nothing else."
    )


def self_correcting_call(requirements: list[dict], *, passes: int = MAX_PASSES):
    """Run deterministic self-correction while preserving usage from every model pass."""
    state: dict[str, list[str]] = {"hard": [], "soft": []}

    def call(*, model, messages, schema, max_attempts, max_tokens):
        per_pass = max(1, max_attempts // passes)
        current = list(messages)
        total_input = 0
        total_output = 0
        total_attempts = 0
        has_usage = False
        result = None
        parsed = None

        def add_usage(holder):
            nonlocal total_input, total_output, has_usage
            usage = getattr(holder, "usage", None)
            if usage is None:
                return
            input_tokens = getattr(usage, "input_tokens", None)
            output_tokens = getattr(usage, "output_tokens", None)
            if (
                isinstance(input_tokens, int) and not isinstance(input_tokens, bool)
                and input_tokens >= 0
                and isinstance(output_tokens, int) and not isinstance(output_tokens, bool)
                and output_tokens >= 0
            ):
                total_input += input_tokens
                total_output += output_tokens
                has_usage = True

        def attach_totals(exc):
            if has_usage:
                exc.usage = SimpleNamespace(
                    input_tokens=total_input,
                    output_tokens=total_output,
                )
            exc.attempts = total_attempts
            return exc

        for _ in range(passes):
            try:
                result = structured_call(
                    model=model,
                    messages=current,
                    schema=schema,
                    max_attempts=per_pass,
                    max_tokens=max_tokens,
                )
            except Exception as exc:
                add_usage(exc)
                raise attach_totals(exc)

            add_usage(result)
            attempts = getattr(result, "attempts", 1)
            total_attempts += attempts if isinstance(attempts, int) and attempts > 0 else 1

            parsed = unwrap_parsed(result, schema)
            state["hard"], state["soft"] = plan_issues(parsed, requirements)
            if not state["hard"]:
                break

            log.warning("Agent 2 plan needs another pass: %s", state["hard"])
            current = [
                *current,
                {"role": "assistant", "content": result.raw_text},
                {"role": "user", "content": _feedback(state["hard"], state["soft"])},
            ]

        if state["hard"]:
            exc = PlanQualityError(state["hard"])
            raise attach_totals(exc)

        # Return a normalized result so the runner sees the aggregate, not just
        # the usage from the final correction pass.
        aggregate_usage = (
            SimpleNamespace(input_tokens=total_input, output_tokens=total_output)
            if has_usage else getattr(result, "usage", None)
        )
        return SimpleNamespace(
            parsed=parsed,
            value=parsed,
            raw_text=getattr(result, "raw_text", ""),
            attempts=total_attempts or 1,
            usage=aggregate_usage,
        )

    call.state = state  # type: ignore[attr-defined]
    return call


# Batching limits the size of each generated planning document.
BATCH_REQUIREMENTS = 3
# A batch that leaves an approved requirement without a story gets one deterministic
# self-correction pass before the whole plan fails.
BATCH_CORRECTION_PASSES = 2
RECONCILIATION_OUTPUT_TOKENS = 1024


class _DependencyEdge(BaseModel):
    predecessor: str
    successor: str


class _DependencyReconciliation(BaseModel):
    edges: list[_DependencyEdge]


def _batches(items: list[dict], size: int) -> list[list[dict]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def _usage_values(holder) -> tuple[int, int] | None:
    usage = getattr(holder, "usage", None)
    if usage is None:
        return None
    input_tokens = getattr(usage, "input_tokens", None)
    output_tokens = getattr(usage, "output_tokens", None)
    if (
        isinstance(input_tokens, int) and not isinstance(input_tokens, bool)
        and input_tokens >= 0
        and isinstance(output_tokens, int) and not isinstance(output_tokens, bool)
        and output_tokens >= 0
    ):
        return input_tokens, output_tokens
    return None


def _globalize_batches(batch_outputs: list[PlanningOutput]) -> tuple[list[dict], list[dict], dict[str, str]]:
    stories: list[dict] = []
    tasks: list[dict] = []
    task_batch: dict[str, str] = {}
    global_task_refs: dict[tuple[int, str], str] = {}
    global_story_refs: dict[tuple[int, str], str] = {}

    story_number = 0
    task_number = 0

    for batch_index, output in enumerate(batch_outputs):
        for story in output.stories:
            story_number += 1
            old_ref = story.ref
            new_ref = f"S{story_number}"
            global_story_refs[(batch_index, old_ref)] = new_ref

            item = story.model_dump()
            item["ref"] = new_ref
            item["order"] = story_number
            stories.append(item)

        for task in output.tasks:
            task_number += 1
            global_task_refs[(batch_index, task.ref)] = f"T{task_number}"

    for batch_index, output in enumerate(batch_outputs):
        local_tasks = {task.ref: task for task in output.tasks}
        for task in output.tasks:
            new_ref = global_task_refs[(batch_index, task.ref)]
            item = task.model_dump()
            item["ref"] = new_ref
            item["story_ref"] = global_story_refs[(batch_index, task.story_ref)]
            item["depends_on"] = [
                global_task_refs[(batch_index, dep)]
                for dep in task.depends_on
            ]
            task_batch[new_ref] = str(batch_index)
            tasks.append(item)

    return stories, tasks, task_batch


def _reconcile_dependencies(
    *,
    model,
    stories: list[dict],
    tasks: list[dict],
    task_batch: dict[str, str],
    max_tokens: int,
):
    task_summary = [
        {
            "ref": task["ref"],
            "batch": task_batch[task["ref"]],
            "story_ref": task["story_ref"],
            "title": task["title"],
            "rationale": task.get("rationale"),
            "existing_dependencies": task["depends_on"],
        }
        for task in tasks
    ]

    messages = [
        {
            "role": "system",
            "content": (
                "You are a dependency auditor. Return JSON matching the supplied schema. "
                "Identify only necessary dependencies between tasks belonging to DIFFERENT batches. "
                "Do not repeat existing dependencies. Do not add dependencies within the same batch. "
                "Do not invent tasks or references. A dependency means the predecessor must finish "
                "before the successor can start. Prefer no edge over an uncertain edge. "
                "Never create a cycle."
            ),
        },
        {
            "role": "user",
            "content": (
                "Review this complete plan and return cross-batch dependency edges. "
                "For each edge, predecessor is the task that must happen first, and successor "
                "is the task that depends on it.\n\n"
                + json.dumps(
                    {"stories": stories, "tasks": task_summary},
                    ensure_ascii=False,
                )
            ),
        },
    ]

    result = structured_call(
        model=model,
        messages=messages,
        schema=_DependencyReconciliation,
        max_attempts=1,
        max_tokens=min(max_tokens, RECONCILIATION_OUTPUT_TOKENS),
    )
    try:
        parsed = unwrap_parsed(result, _DependencyReconciliation)
        known = {task["ref"] for task in tasks}
        existing = {
            (task["ref"], dependency)
            for task in tasks
            for dependency in task["depends_on"]
        }

        additions: set[tuple[str, str]] = set()
        for edge in parsed.edges:
            predecessor = edge.predecessor
            successor = edge.successor

            if predecessor not in known or successor not in known:
                raise PlanQualityError([
                    f"dependency reconciliation returned an unknown task reference: "
                    f"{predecessor} -> {successor}"
                ])
            if predecessor == successor:
                raise PlanQualityError([
                    f"dependency reconciliation returned a self-dependency: {predecessor}"
                ])
            if task_batch[predecessor] == task_batch[successor]:
                raise PlanQualityError([
                    f"dependency reconciliation returned a same-batch edge: "
                    f"{predecessor} -> {successor}"
                ])
            if (successor, predecessor) in existing:
                continue
            if (predecessor, successor) in existing or (predecessor, successor) in additions:
                raise PlanQualityError([
                    f"dependency reconciliation returned a reverse edge: "
                    f"{predecessor} -> {successor}"
                ])
            additions.add((successor, predecessor))

        by_ref = {task["ref"]: task for task in tasks}
        for successor, predecessor in additions:
            if predecessor not in by_ref[successor]["depends_on"]:
                by_ref[successor]["depends_on"].append(predecessor)

        return result

    except Exception as exc:
        usage = getattr(result, "usage", None)
        if getattr(exc, "usage", None) is None and usage is not None:
            exc.usage = usage

        attempts = getattr(result, "attempts", 0)
        if not getattr(exc, "attempts", 0):
            exc.attempts = attempts

        raise



def _validate_final_plan(stories: list[dict], tasks: list[dict], requirements: list[dict]) -> PlanningOutput:
    requirement_ids = [int(item["id"]) for item in requirements]
    stories_by_requirement: dict[int, int] = {}
    for story in stories:
        rid = int(story["requirement_id"])
        stories_by_requirement[rid] = stories_by_requirement.get(rid, 0) + 1

    duplicates = [
        rid for rid, count in stories_by_requirement.items()
        if count != 1
    ]
    missing = sorted(set(requirement_ids) - set(stories_by_requirement))
    unexpected = sorted(set(stories_by_requirement) - set(requirement_ids))

    if duplicates or missing or unexpected:
        raise PlanQualityError([
            f"expected exactly one story per approved requirement; "
            f"duplicates={duplicates}, missing={missing}, unexpected={unexpected}"
        ])

    # Keep task order local to each story, as required by PlanningOutput.
    counters: dict[str, int] = {}
    for task in tasks:
        story_ref = task["story_ref"]
        counters[story_ref] = counters.get(story_ref, 0) + 1
        task["order"] = counters[story_ref]

    final = PlanningOutput.model_validate({"stories": stories, "tasks": tasks})
    hard, _ = plan_issues(final, requirements)
    if hard:
        raise PlanQualityError(hard)
    return final


def generate_plan(
    *, project_id: int, requirements: list[dict], context: PlanningContext | None = None,
    job_id: int | None = None
) -> PlanRun:
    if not requirements:
        raise ValueError("Agent 2 needs at least one approved requirement")

    flags = injection_flags(requirements)
    ctx_flags = context_flags(context)
    if flags or ctx_flags:
        log.warning(
            "instruction-like text in Agent-2 input of project %s: requirements=%s context=%s",
            project_id, flags, ctx_flags,
        )

    batches = _batches(requirements, BATCH_REQUIREMENTS)
    batch_messages = [build_messages(batch, context) for batch in batches]

    # One reconciliation call follows the bounded batch calls.
    # The reservation is an up-front guard, not a hard cap: one pass over every batch
    # plus one retry. The run records its real usage when it finishes, and a call is
    # rejected only when this estimate itself does not fit the job budget.
    total_calls = len(batches) * BATCH_CORRECTION_PASSES + 1
    output_limit = settings.llm_max_output_tokens

    batch_input_reserve = sum(estimate_input_tokens(messages) for messages in batch_messages)

    # The reconciliation call reads one story per requirement plus a few tasks each.
    # 150 tokens per requirement is a generous bound for that JSON (the real call is ~2-3k
    # for a 19-requirement plan), and keeps the whole reservation under the default budget.
    reconciliation_input_reserve = (
        estimate_input_tokens(batch_messages[0]) + max(2000, len(requirements) * 150)
    )
    retry_input_reserve = estimate_input_tokens(batch_messages[0]) + output_limit + 500

    reserve_input = batch_input_reserve + reconciliation_input_reserve + retry_input_reserve
    reserve_output = (len(batches) + 1) * output_limit + RECONCILIATION_OUTPUT_TOKENS

    loop_state: dict[str, list[str]] = {"soft": []}

    def batched_call(*, model, messages, schema, max_attempts, max_tokens):
        total_input = 0
        total_output = 0
        actual_attempts = 0
        has_usage = False

        def collect(holder):
            nonlocal total_input, total_output, actual_attempts, has_usage
            values = _usage_values(holder)
            if values is not None:
                total_input += values[0]
                total_output += values[1]
                has_usage = True
            attempts = getattr(holder, "attempts", 0)
            if isinstance(attempts, int) and not isinstance(attempts, bool) and attempts > 0:
                actual_attempts += attempts

        def attach(exc):
            if has_usage:
                exc.usage = SimpleNamespace(
                    input_tokens=total_input,
                    output_tokens=total_output,
                )
            exc.attempts = actual_attempts
            return exc

        batch_outputs: list[PlanningOutput] = []
        all_soft: list[str] = []

        for batch_index, batch in enumerate(batches):
            batch_loop = self_correcting_call(
                batch,
                passes=BATCH_CORRECTION_PASSES,
            )
            try:
                result = batch_loop(
                    model=model,
                    messages=batch_messages[batch_index],
                    schema=PlanningOutput,
                    max_attempts=BATCH_CORRECTION_PASSES,
                    max_tokens=max_tokens,
                )
            except Exception as exc:
                collect(exc)
                raise attach(exc)

            collect(result)
            batch_outputs.append(unwrap_parsed(result, PlanningOutput))
            all_soft.extend(batch_loop.state["soft"])

        try:
            stories, tasks, task_batch = _globalize_batches(batch_outputs)
            reconciliation_messages = None
            reconciliation_result = _reconcile_dependencies(
                model=model,
                stories=stories,
                tasks=tasks,
                task_batch=task_batch,
                max_tokens=max_tokens,
            )
            collect(reconciliation_result)
        except Exception as exc:
            collect(exc)
            raise attach(exc)

        # Final schema validation catches unknown refs, duplicate refs and cycles.
        try:
            final = _validate_final_plan(stories, tasks, requirements)
        except Exception as exc:
            raise attach(exc)

        loop_state["soft"] = all_soft
        aggregate_usage = (
            SimpleNamespace(input_tokens=total_input, output_tokens=total_output)
            if has_usage else None
        )
        return SimpleNamespace(
            parsed=final,
            value=final,
            raw_text="",
            attempts=actual_attempts or total_calls,
            usage=aggregate_usage,
        )

    messages_for_audit = build_messages(requirements, context)
    run: StructuredRun = run_structured(
        project_id=project_id,
        job_id=job_id,
        agent="agent2_plan",
        prompt_version=PROMPT_VERSION,
        messages=messages_for_audit,
        schema=PlanningOutput,
        max_attempts=total_calls,
        call=batched_call,
        reserve_input_tokens=reserve_input,
        reserve_output_tokens=reserve_output,
    )

    return PlanRun(
        parsed=run.parsed,
        run_id=run.run_id,
        soft_issues=list(loop_state["soft"]),
    )

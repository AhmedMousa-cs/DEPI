"""Minimal execution state for the unified project orchestration graph."""
from typing import Literal, TypedDict


ORCHESTRATOR_GRAPH_VERSION = "orchestrator-1"
OrchestratorMode = Literal["initial", "rebuild"]
OrchestratorStage = Literal[
    "route_entry",
    "extraction",
    "scope_gate",
    "planning",
    "planning_review",
    "scheduling",
    "risk",
    "plan_gate",
    "finalize",
]


class OrchestratorState(TypedDict, total=False):
    graph_version: str
    project_id: int
    run_id: str
    mode: OrchestratorMode
    start_stage: str
    stage: OrchestratorStage
    cycle: int
    plan_version_id: int | None
    gate_id: str | None
    stale_marker_max_id: int | None
    outcome: Literal["approved", "plan_rejected"] | None
    requirements_changed: bool
    needs_review: bool

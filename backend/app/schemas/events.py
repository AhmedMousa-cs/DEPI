"""Schemas for M7 PR 2A execution events and event interpreter."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EventCategory = Literal["delay", "blocker", "scope_addition", "resource", "general"]
EventSeverity = Literal["low", "medium", "high", "critical"]
EventType = Literal["blocker_note", "progress", "completion_claim", "general"]


class ExecutionEventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    raw_text: str = Field(min_length=3, max_length=5000)
    target_task_id: int | None = Field(default=None, gt=0)
    event_type: EventType | None = None
    milestone_id: int | None = Field(default=None, gt=0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    evidence: str | list[str] | None = None


class ExecutionEventInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=3, max_length=255)
    category: EventCategory = "general"
    event_type: EventType = "progress"
    severity: EventSeverity = "low"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence: str | list[str] | None = None
    suggested_action: str | None = Field(default=None, max_length=2000)
    target_task_id: int | None = Field(default=None, gt=0)
    milestone_id: int | None = Field(default=None, gt=0)


class ExecutionEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    raw_text: str
    summary: str
    category: str
    event_type: str
    severity: str
    confidence: float
    evidence: str | list[str] | None = None
    suggested_action: str | None = None
    target_task_id: int | None = None
    milestone_id: int | None = None
    created_by: str
    run_id: int | None = None
    created_at: datetime


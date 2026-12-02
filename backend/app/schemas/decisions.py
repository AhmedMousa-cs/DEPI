"""Pydantic v2 schemas for decisions and structured options."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, AliasChoices


class DecisionOptionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    context_type: str = Field(default="general", min_length=1, max_length=100)
    context_id: int | None = Field(default=None, gt=0)
    summary: str = Field(default="")


class DecisionOptionItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    title: str
    impact_summary: str
    recommended_trigger_type: str
    constraints: dict[str, Any] | None = None
    feasible: bool = True
    affected_task_ids: list[int] = Field(default_factory=list)


class DecisionOptionsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    options: list[DecisionOptionItem]
    past_memory: list[dict[str, Any]] | list[Any] | None = None


class DecisionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(..., min_length=1, max_length=255)
    rationale: str = Field(..., min_length=1)
    chosen_option_key: str = Field(..., min_length=1, max_length=100)
    options: list[dict[str, Any]] | None = None
    constraints: dict[str, Any] | None = None
    source_event_id: int | None = Field(default=None, gt=0)
    source_change_id: int | None = Field(default=None, gt=0)


class DecisionApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    input_revision: str | None = Field(default=None, max_length=100)


class DecisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    project_id: int | None = None
    title: str | None = None
    reason: str | None = Field(default=None, validation_alias=AliasChoices("reason", "rationale"))
    rationale: str | None = Field(default=None, validation_alias=AliasChoices("rationale", "reason"))
    chosen_option_key: str | None = None
    status: str = "recorded"
    options_json: list[dict[str, Any]] | None = None
    constraints_json: dict[str, Any] | None = None
    source_event_id: int | None = None
    source_change_id: int | None = None
    decided_by: int | None = None
    decided_at: datetime | str | None = None

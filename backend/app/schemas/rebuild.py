"""Pydantic schemas for selective rebuild, rebuild runs, milestones, and task locking."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class RebuildCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    trigger_type: str = Field(..., min_length=1, max_length=100)
    input_revision: str = Field(..., min_length=1, max_length=100)
    decision_id: int | None = Field(default=None, gt=0)
    risk_only: bool = Field(default=False)


class RebuildRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    trigger_type: str
    earliest_stage: str
    input_revision: str
    decision_id: int | None = None
    risk_only: bool
    status: str
    summary_json: dict[str, Any] | None = None
    created_at: datetime


class MilestoneCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(..., min_length=2, max_length=255)
    due_date: date | None = None
    description: str | None = None


class MilestoneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    title: str
    due_date: date | None = None
    description: str | None = None
    created_at: datetime | None = None


class TaskLockUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    is_locked: bool
    milestone_id: int | None = Field(default=None, gt=0)

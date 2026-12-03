"""Retired public API for the LangGraph spike; its checkpoints remain archived as evidence."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.common import get_project_or_404
from app.auth.dependencies import require_project_access, require_role
from app.db.models import User
from app.db.session import get_db
from app.orchestrator.graph import MAX_INPUT_CHARS

router = APIRouter(prefix="/projects/{project_id}/graph", tags=["graph"])


class StartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_text: str = Field(min_length=1, max_length=MAX_INPUT_CHARS)


class ResumeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected", "modified"]
    comment: str = Field(default="", max_length=2000)


def _retired(project_id: int):
    raise HTTPException(410, {
        "code": "spike_graph_retired",
        "message": f"The spike graph is retired. Use /projects/{project_id}/orchestrator instead.",
    })


@router.post("/start")
def start_graph(project_id: int, body: StartBody, db: Session = Depends(get_db),
                user: User = Depends(require_role("PM"))):
    get_project_or_404(db, project_id)
    _retired(project_id)


@router.post("/resume")
def resume_graph(project_id: int, body: ResumeBody, db: Session = Depends(get_db),
                 user: User = Depends(require_role("PM"))):
    get_project_or_404(db, project_id)
    _retired(project_id)


@router.get("/status")
def graph_status(project_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_project_access)):
    get_project_or_404(db, project_id)
    return {
        "project_id": project_id,
        "state": "retired",
        "message": "The spike graph is retired; archived checkpoints are preserved as evidence.",
    }

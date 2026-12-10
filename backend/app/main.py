from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import notifications
from app.api.supervisor import router as supervisor_router
from app.api.orchestrator import router as orchestrator_router
from app.api.auth import router as auth_router
from app.api.changes import router as changes_router
from app.api.decisions import router as decisions_router
from app.api.events import router as events_router
from app.api.graph import router as graph_router
from app.api.jobs import router as jobs_router
from app.api.plan import router as plan_router
from app.api.planning import router as planning_router
from app.api.portfolio import router as portfolio_router
from app.api.projects import router as projects_router
from app.api.rebuild import router as rebuild_router
from app.api.reports import router as reports_router
from app.api.review import router as review_router
from app.api.scheduling import router as scheduling_router
from app.api.scope import router as scope_router
from app.api.sources import router as sources_router
from app.api.team import router as team_router
from app.api.users import router as users_router
from app.orchestrator.checkpoints import initialize_postgres_checkpoints


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await run_in_threadpool(initialize_postgres_checkpoints)
    yield


app = FastAPI(title="NEXUS", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500", "http://127.0.0.1:5500"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(changes_router)
app.include_router(events_router)
app.include_router(users_router)
app.include_router(projects_router)
app.include_router(sources_router)
app.include_router(team_router)
app.include_router(jobs_router)
app.include_router(orchestrator_router)
app.include_router(graph_router)
app.include_router(portfolio_router)
app.include_router(reports_router)
app.include_router(review_router)
app.include_router(scope_router)
app.include_router(planning_router)
app.include_router(plan_router)
app.include_router(scheduling_router)
app.include_router(rebuild_router)
app.include_router(decisions_router)
app.include_router(supervisor_router)
app.include_router(notifications.router)


@app.get("/health")
def health():
    return {"status": "ok"}


# The Railway image includes the SPA and serves it from the same origin as the API.
# Local development can continue to serve frontend/ separately.
frontend_dir = Path(__file__).resolve().parents[1] / "frontend"
if frontend_dir.is_dir():
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")

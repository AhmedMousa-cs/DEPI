"""Insert-only M8 demo portfolio seed. Run manually with ``python -m app.seed_portfolio``."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import ExecutionEvent, Project, Requirement, Task, TeamMember, User, UserStory
from app.db.session import SessionLocal


PORTFOLIO = (
    ("Project A — Campus Connect", "Student services portal", "active", 68),
    ("Project B — Market Square", "Local marketplace", "planning", 42),
    ("Project C — Clinic Flow", "Clinic booking and records demo", "active", 16),
)


def seed_portfolio() -> None:
    """Create missing demo records only; existing rows and user data are never changed."""
    with SessionLocal() as db:
        pm = db.scalar(select(User).where(User.email == "pm@nexus.test"))
        if pm is None:
            raise RuntimeError("Create the demo PM first with python -m app.seed")
        for index, (name, goal, status, progress) in enumerate(PORTFOLIO):
            project = db.scalar(select(Project).where(Project.name == name))
            if project is None:
                project = Project(
                    name=name, goal=goal, owner_id=pm.id, status=status,
                    start_date=date.today() - timedelta(days=30),
                    end_date=date.today() + timedelta(days=(45 if index != 2 else 10)),
                )
                db.add(project)
                db.flush()
                db.add(TeamMember(
                    project_id=project.id,
                    name=("Amina Saleh", "Omar Hassan", "Lina Adel")[index],
                    role_title="Project lead", skills=["delivery", "planning"],
                    capacity_hours_per_week=40, is_leader=True,
                ))
                requirement = Requirement(
                    project_id=project.id, type="functional",
                    text=f"{goal}: users can complete the primary workflow.",
                    module="Core workflow", priority="high", status="approved",
                    quote_verified=True, confidence=1.0, created_by_agent="m8_demo_seed",
                )
                db.add(requirement)
                db.flush()
                story = UserStory(
                    project_id=project.id, requirement_id=requirement.id,
                    text=f"As a user, I can use the {goal.lower()} workflow.",
                    acceptance_criteria=["The primary workflow completes successfully."],
                    review_status="approved", confidence=1.0, created_by_agent="m8_demo_seed",
                )
                db.add(story)
                db.flush()
                task_end = date.today() - timedelta(days=2) if index == 2 else date.today() + timedelta(days=5 + index)
                db.add(Task(
                    project_id=project.id, story_id=story.id,
                    title=f"Deliver {goal.lower()} workflow", estimate_hours=24,
                    status="in_progress" if index != 0 else "done",
                    progress_pct=progress, start=date.today() - timedelta(days=7), end=task_end,
                    review_status="approved", confidence=1.0, created_by_agent="m8_demo_seed",
                ))
            if index == 2:
                seeded_blocker = db.scalar(select(ExecutionEvent.id).where(
                    ExecutionEvent.project_id == project.id,
                    ExecutionEvent.created_by == "m8_demo_seed",
                    ExecutionEvent.event_type == "blocker",
                ))
                if seeded_blocker is None:
                    db.add(ExecutionEvent(
                        project_id=project.id,
                        raw_text="Demo blocker: clinic records integration is waiting on an external API.",
                        summary="Clinic records integration is blocked",
                        category="schedule", event_type="blocker", severity="high",
                        confidence=1.0,
                        evidence=["Demo portfolio seed: open blocker for supervisor alert demonstration."],
                        suggested_action="Review the API dependency with the clinic integration team.",
                        created_by="m8_demo_seed",
                        created_at=datetime.now(timezone.utc) - timedelta(days=5),
                    ))
        db.commit()


if __name__ == "__main__":
    seed_portfolio()

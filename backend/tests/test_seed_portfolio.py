from sqlalchemy import select

from app.db.models import Project, User
from app.db.session import SessionLocal
from app.seed_portfolio import PORTFOLIO, seed_portfolio
from app.supervisor.recommend import project_facts
from app.supervisor.rules import evaluate_supervisor_rules


def test_portfolio_seed_is_idempotent_and_preserves_existing_data():
    seed_portfolio()
    with SessionLocal() as db:
        project = db.scalar(select(Project).where(Project.name == PORTFOLIO[0][0]))
        assert project is not None
        original_goal = project.goal
        project.goal = "PM edit survives another seed"
        db.commit()

    seed_portfolio()
    with SessionLocal() as db:
        project = db.scalar(select(Project).where(Project.name == PORTFOLIO[0][0]))
        assert project.goal == "PM edit survives another seed"
        assert db.scalar(select(Project.id).where(Project.name == PORTFOLIO[2][0])) is not None
        assert original_goal != project.goal


def test_seeded_project_c_persisted_evidence_triggers_supervisor_rule():
    seed_portfolio()
    with SessionLocal() as db:
        pm = db.scalar(select(User).where(User.email == "pm@nexus.test"))
        facts = project_facts(db, pm)
        alerts = evaluate_supervisor_rules(facts)
        project_c = next(p for p in facts if p["name"] == PORTFOLIO[2][0])
        project_alerts = [a for a in alerts if a["project_id"] == project_c["id"]]

    assert project_alerts
    assert any(a["rule"] == "stale_blocker" and a.get("event_id") for a in project_alerts)

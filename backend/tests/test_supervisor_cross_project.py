"""The supervisor's person_overloaded rule must see the cross-project total load."""
from datetime import date, timedelta

from sqlalchemy import select

from app.db.models import User
from app.db.session import SessionLocal
from app.services.portfolio import portfolio_resources
from app.supervisor.recommend import project_facts
from app.supervisor.rules import evaluate_supervisor_rules
from helpers import make_project, pm_headers
from test_portfolio_api import _seed_member, _seed_story_task

TODAY = date.today()


def test_person_overloaded_detects_cross_project_total_not_per_project():
    pm = pm_headers()
    p1 = make_project(pm, name="Alpha")["id"]
    p2 = make_project(pm, name="Beta")["id"]
    p3 = make_project(pm, name="Gamma")["id"]
    omar_a = _seed_member(p1, "Omar Hassan", capacity=40.0)
    omar_b = _seed_member(p2, "Omar Hassan", capacity=40.0)
    _seed_member(p3, "Omar Hassan", capacity=40.0)  # membership with no hours on Gamma

    # 24h/week on Alpha (60%) + 28h/week on Beta (70%): each project is below 100%,
    # but the person's real load is 52h against a 40h capacity.
    _seed_story_task(p1, "A1", estimate=24, start=TODAY, end=TODAY + timedelta(days=6),
                     member_id=omar_a)
    _seed_story_task(p2, "B1", estimate=28, start=TODAY, end=TODAY + timedelta(days=6),
                     member_id=omar_b)

    with SessionLocal() as s:
        pm_user = s.scalar(select(User).where(User.email == "pm@nexus.test"))
        per_project = [
            r for r in portfolio_resources(s, pm_user)["members"]
            if r["member_id"] in {omar_a, omar_b}
        ]
        facts = project_facts(s, pm_user)

    # Neither project alone is over capacity; the old per-project flag would be False.
    assert len(per_project) == 2
    assert all(r["utilization_pct"] < 100 and not r["overallocated"] for r in per_project)

    alerts = evaluate_supervisor_rules(facts)
    overloaded = [a for a in alerts if a["rule"] == "person_overloaded"]
    assert {a["member_id"] for a in overloaded} == {omar_a, omar_b}
    assert all(a["project_name"] != "Gamma" for a in overloaded)  # zero hours is not a booking
    assert all("across projects" in a["message"] for a in overloaded)
    by_member = {a["member_id"]: a for a in overloaded}
    assert by_member[omar_a]["total_hours_per_week"] == 52.0
    assert by_member[omar_a]["capacity_hours_per_week"] == 40.0
    assert by_member[omar_a]["utilization_pct"] == 130
    assert by_member[omar_a]["projects"] == ["Alpha", "Beta"]

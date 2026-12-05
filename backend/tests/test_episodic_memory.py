"""M4: episodic memory — project isolation, recency limit, and prompt rendering."""
from app.agents import agent1_extract
from app.db.models import Requirement
from app.db.session import SessionLocal
from app.memory.episodic import get_requirement_corrections
from helpers import make_project, pm_headers


def seed_decided(project_id, n=3, commented=True):
    with SessionLocal() as s:
        rows = [
            Requirement(
                project_id=project_id,
                type="functional",
                text=f"Req {i}",
                status="rejected",
                locked_by_pm=True,
                pm_comment=f"duplicate of another item {i}" if commented else None,
                created_by_agent="agent1_extract",
            )
            for i in range(n)
        ]
        s.add_all(rows)
        s.commit()


def test_only_locked_commented_rows_count_as_examples():
    pid = make_project(pm_headers())["id"]
    seed_decided(pid, n=2, commented=True)
    seed_decided(pid, n=2, commented=False)  # locked لكن من غير comment - لازم تتفلتر
    with SessionLocal() as s:
        examples = get_requirement_corrections(s, pid)
    assert len(examples) == 2
    assert all(e["pm_comment"] for e in examples)


def test_project_isolation_never_leaks_another_projects_corrections():
    pm = pm_headers()
    a = make_project(pm, name="A")["id"]
    b = make_project(pm, name="B")["id"]
    seed_decided(a, n=3)
    with SessionLocal() as s:
        assert get_requirement_corrections(s, b) == []
        assert len(get_requirement_corrections(s, a)) == 3


def test_limit_is_respected():
    pid = make_project(pm_headers())["id"]
    seed_decided(pid, n=8)
    with SessionLocal() as s:
        assert len(get_requirement_corrections(s, pid, limit=3)) == 3


def test_episodic_block_is_rendered_separately_from_untrusted_sources():
    examples = [
        {
            "text": "Online payments",
            "type": "feature",
            "decision": "rejected",
            "pm_comment": "out of scope for v1",
        }
    ]
    msgs = agent1_extract.build_messages(
        [{"id": 1, "kind": "transcript", "title": "t", "content_text": "some text"}],
        episodic_examples=examples,
    )
    user = msgs[1]["content"]
    assert "Prior PM decisions" in user
    assert "out of scope for v1" in user
    # مش متلفوف جوه UNTRUSTED_SOURCE markers
    guidance_start = user.index("Prior PM decisions")
    assert "<<<UNTRUSTED_SOURCE" not in user[guidance_start:]


def test_no_examples_means_no_block():
    msgs = agent1_extract.build_messages(
        [{"id": 1, "kind": "note", "title": "t", "content_text": "x"}], episodic_examples=None
    )
    assert "Prior PM decisions" not in msgs[1]["content"]

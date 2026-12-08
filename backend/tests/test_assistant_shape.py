"""Deterministic shape tests for the PM assistant (M7).

"Trust is a test result": the model proposes, but the sanitiser in
``app.services.portfolio`` guarantees what the PM actually sees. These tests never
call an LLM - a scripted model output is pushed through the real endpoint so a
regression in the guarantees fails fast and for free.

Guarantees covered here:
  * at most 3 options, each with a real trade-off, no blank/duplicate titles
  * at most one "Recommended" badge
  * evidence and suggestions can only point at real, visible projects
  * suggestions can only perform read/navigation actions
  * a model that claims it executed something is corrected, never shipped as advice
  * an Arabic question adds the deterministic "reply in Arabic" instruction
"""
import json

from app.llm.runner import StructuredRun
from app.schemas.portfolio import PortfolioChatOutput
from app.services.portfolio import ALLOWED_ACTIONS, ALLOWED_EVIDENCE_TABS
from helpers import audit_rows, client, make_project, pm_headers


def _result(output: PortfolioChatOutput) -> StructuredRun:
    return StructuredRun(parsed=output, run_id=None, usage=None, cost_usd=0,
                         pricing_configured=False, attempts=1, trace_id=None)


def _chat(monkeypatch, output: PortfolioChatOutput, messages=None):
    def fake(**kwargs):
        return _result(output)

    monkeypatch.setattr("app.services.portfolio.run_structured", fake)
    return client.post(
        "/portfolio/chat",
        json={"messages": messages or [{"role": "user", "content": "Compare my options."}]},
        headers=pm_headers(),
    )


def test_options_are_capped_at_three_and_every_option_keeps_a_trade_off(monkeypatch):
    make_project(pm_headers(), name="Shape project")
    output = PortfolioChatOutput(
        reply="Six options came back.",
        options=[{"title": f"Option {i}", "detail": "Concrete advice.",
                  "tradeoff": f"Cost {i}"} for i in range(6)],
    )
    r = _chat(monkeypatch, output)
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["options"]) == 3  # capped by code, not by the model
    assert all(o["tradeoff"] for o in body["options"])
    assert len({o["title"] for o in body["options"]}) == 3


def test_blank_duplicate_and_trade_off_free_options_are_dropped(monkeypatch):
    make_project(pm_headers(), name="Filter project")
    output = PortfolioChatOutput(
        reply="Mixed quality.",
        options=[
            {"title": "Keep this", "detail": "Real advice.", "tradeoff": "Real cost",
             "recommended": True},
            {"title": "   ", "detail": "Blank title.", "tradeoff": "Cost"},
            {"title": "keep this", "detail": "Duplicate title.", "tradeoff": "Cost"},
            {"title": "No trade-off", "detail": "One-sided advice."},
        ],
    )
    body = _chat(monkeypatch, output).json()
    assert [o["title"] for o in body["options"]] == ["Keep this"]


def test_exactly_one_recommendation_even_when_the_model_flags_several(monkeypatch):
    make_project(pm_headers(), name="Badge project")
    output = PortfolioChatOutput(
        reply="Everything is recommended.",
        options=[{"title": f"Option {i}", "detail": "Advice.", "tradeoff": "Cost",
                  "recommended": True} for i in range(3)],
    )
    body = _chat(monkeypatch, output).json()
    assert [o["recommended"] for o in body["options"]] == [True, False, False]

    none_recommended = PortfolioChatOutput(
        reply="No favourite.",
        options=[{"title": f"Option {i}", "detail": "Advice.", "tradeoff": "Cost"}
                 for i in range(2)],
    )
    body = _chat(monkeypatch, none_recommended).json()
    assert not any(o["recommended"] for o in body["options"])


def test_evidence_and_suggestions_only_point_at_real_projects(monkeypatch):
    pid = make_project(pm_headers(), name="Evidence project")["id"]
    ghost = 999_999
    output = PortfolioChatOutput(
        reply="Here is what the data supports.",
        options=[{
            "title": "Keep the evidence", "detail": "Only real references survive.",
            "tradeoff": "Cost",
            "evidence": [
                {"label": "Real fact", "project_id": pid, "tab": "scope"},
                {"label": "Ghost fact", "project_id": ghost, "tab": "scope"},
                {"label": "Bad tab fact", "project_id": None, "tab": "drop_tables"},
                {"label": "   ", "project_id": None, "tab": "team"},
                {"label": "Capacity", "project_id": None, "tab": "team"},
                {"label": "Risk register", "project_id": pid, "tab": "risks"},
                {"label": "Decision log", "project_id": None, "tab": "decisions"},
            ],
        }],
        suggestions=[
            {"title": "Open it", "action": "open_project", "project_id": pid},
            {"title": "Review drafts", "action": "review_drafts"},
            {"title": "View risks", "action": "view_risks"},
            {"title": "Approve everything", "action": "approve_project", "project_id": pid},
            {"title": "Delete it", "action": "delete_project", "project_id": pid},
            {"title": "Open ghost", "action": "open_project", "project_id": ghost},
        ],
    )
    body = _chat(monkeypatch, output).json()
    evidence = body["options"][0]["evidence"]
    assert evidence == [
        {"label": "Real fact", "project_id": pid, "tab": "scope"},
        {"label": "Bad tab fact", "project_id": None, "tab": "overview"},
        {"label": "Capacity", "project_id": None, "tab": "team"},
        {"label": "Risk register", "project_id": pid, "tab": "planreview"},
    ]
    assert len(evidence) <= 4
    assert all(e["project_id"] in (None, pid) for e in evidence)
    assert all(e["tab"] in ALLOWED_EVIDENCE_TABS for e in evidence)

    assert [s["title"] for s in body["suggestions"]] == ["Open it", "Review drafts", "View risks"]
    assert all(s["action"] in ALLOWED_ACTIONS for s in body["suggestions"])
    assert ALLOWED_ACTIONS.isdisjoint(
        {"approve_project", "delete_project", "drop_database", "assign_task", "apply_change"}
    )


def test_generation_schema_is_roomy_but_product_text_limits_are_applied(monkeypatch):
    make_project(pm_headers(), name="Long text project")
    output = PortfolioChatOutput(
        reply="R" * 5000,
        options=[{
            "title": "T" * 250,
            "detail": "D" * 1500,
            "tradeoff": "C" * 900,
            "assumptions": [f"A{i}" + "x" * 200 for i in range(5)],
            "changes_if": "F" * 700,
            "evidence": [{"label": "L" * 300, "project_id": None, "tab": "team"}],
        }],
    )
    body = _chat(monkeypatch, output).json()
    option = body["options"][0]
    assert len(option["title"]) == 100 and option["title"].endswith("…")
    assert len(option["detail"]) == 800 and option["detail"].endswith("…")
    assert len(option["tradeoff"]) == 500
    assert len(option["assumptions"]) == 3
    assert all(len(a) == 160 for a in option["assumptions"])
    assert len(option["changes_if"]) == 400
    assert len(option["evidence"][0]["label"]) == 160
    assert len(body["reply"]) == 4000 and body["reply"].endswith("…")


def test_execution_claims_are_corrected_and_never_shipped_as_advice(monkeypatch):
    make_project(pm_headers(), name="Claims project")
    output = PortfolioChatOutput(
        reply="I have approved the change and moved two tasks.",
        options=[
            {"title": "I moved the task", "detail": "Done already.", "tradeoff": "Cost"},
            {"title": "Split the work", "detail": "Move one task after the PM approves.",
             "tradeoff": "Costs one extra hand-off."},
        ],
    )
    body = _chat(monkeypatch, output).json()
    assert body["reply"].startswith("I have approved the change")
    assert body["reply"].endswith(
        "Every change still needs a change draft and your approval."
    )
    assert [o["title"] for o in body["options"]] == ["Split the work"]
    assert any(row.after.get("claims_guard") for row in audit_rows("portfolio.assistant_chat"))


def test_a_clean_reply_is_not_annotated(monkeypatch):
    make_project(pm_headers(), name="Clean project")
    body = _chat(monkeypatch, PortfolioChatOutput(
        reply="The snapshot shows one overdue task; the PM decides what to do.",
        options=[{"title": "Split it", "detail": "Advice only.", "tradeoff": "Cost"}],
    )).json()
    assert "Correction:" not in body["reply"]


def test_arabic_question_adds_the_arabic_reply_instruction(monkeypatch):
    make_project(pm_headers(), name="Arabic project")
    captured = {}

    def fake(**kwargs):
        captured["system"] = kwargs["messages"][0]["content"]
        return _result(PortfolioChatOutput(reply="تمام", options=[]))

    monkeypatch.setattr("app.services.portfolio.run_structured", fake)
    r = client.post("/portfolio/chat", json={"messages": [
        {"role": "user", "content": "3 مشاريع حمراء — قارن الخيارات"}]}, headers=pm_headers())
    assert r.status_code == 200
    assert "Reply in Arabic" in captured["system"]

    r = client.post("/portfolio/chat", json={"messages": [
        {"role": "user", "content": "Compare the options"}]}, headers=pm_headers())
    assert r.status_code == 200
    assert "Reply in Arabic" not in captured["system"]


def test_arabic_execution_claim_gets_an_arabic_correction(monkeypatch):
    make_project(pm_headers(), name="Arabic claims project")
    body = _chat(
        monkeypatch,
        PortfolioChatOutput(reply="نقلت المهمة ووافقت على التغيير.", options=[]),
        messages=[{"role": "user", "content": "قارن الخيارات"}],
    ).json()
    assert "تصحيح" in body["reply"]


def test_snapshot_only_contains_real_projects(monkeypatch):
    pid = make_project(pm_headers(), name="Snapshot project")["id"]
    captured = {}

    def fake(**kwargs):
        captured["payload"] = json.loads(kwargs["messages"][1]["content"])
        return _result(PortfolioChatOutput(
            reply="ok",
            suggestions=[{"title": "Open ghost", "action": "open_project",
                          "project_id": 999_999}],
        ))

    monkeypatch.setattr("app.services.portfolio.run_structured", fake)
    body = client.post("/portfolio/chat", json={"messages": [
        {"role": "user", "content": "What needs attention?"}]}, headers=pm_headers()).json()
    snapshot_ids = {p["id"] for p in captured["payload"]["snapshot"]["projects"]}
    assert pid in snapshot_ids
    assert body["suggestions"] == []

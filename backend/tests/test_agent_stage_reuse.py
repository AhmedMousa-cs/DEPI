"""Job handlers remain thin wrappers around callable agent stage functions."""
import pytest

from app.services import agent1_job, agent2_job, agent3_job, agent4_job


@pytest.mark.parametrize(
    ("module", "handler", "stage"),
    [
        (agent1_job, "run_agent1_extract", "run_agent1_extract_stage"),
        (agent2_job, "run_agent2_plan", "run_agent2_plan_stage"),
        (agent3_job, "run_agent3_schedule", "run_agent3_schedule_stage"),
        (agent4_job, "run_agent4_review", "run_agent4_review_stage"),
    ],
)
def test_job_handler_delegates_to_reusable_stage(module, handler, stage, monkeypatch):
    ctx, params = object(), {"stage_input": "kept"}
    expected = f"{handler}:result"
    calls = []

    def run_stage(got_ctx, got_params):
        calls.append((got_ctx, got_params))
        return expected

    monkeypatch.setattr(module, stage, run_stage)

    assert getattr(module, handler)(ctx, params) == expected
    assert calls == [(ctx, params)]

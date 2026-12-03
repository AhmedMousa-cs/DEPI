from types import SimpleNamespace

import pytest

from app.agents import agent2_plan as agent2
from app.schemas.planning import PlanningOutput


def make_plan(requirements):
    stories = []
    tasks = []

    for index, requirement in enumerate(requirements, start=1):
        story_ref = f"S{index}"
        task_ref = f"T{index}"

        stories.append({
            "ref": story_ref,
            "requirement_id": requirement["id"],
            "text": f"Implement requirement {requirement['id']} for the user",
            "acceptance_criteria": [
                "The user can complete the expected action",
                "The system confirms the result",
            ],
            "confidence": 0.9,
        })
        tasks.append({
            "ref": task_ref,
            "story_ref": story_ref,
            "title": f"Implement feature {index}",
            "estimate_hours": 2.0,
            "depends_on": [],
            "confidence": 0.9,
            "rationale": "Required to deliver the approved behavior.",
        })

    return PlanningOutput.model_validate({
        "stories": stories,
        "tasks": tasks,
    })


def test_batches_split_requirements_without_losing_items():
    requirements = [{"id": i} for i in range(1, 21)]

    batches = agent2._batches(requirements, 3)

    assert [len(batch) for batch in batches] == [3, 3, 3, 3, 3, 3, 2]
    assert [item["id"] for batch in batches for item in batch] == list(range(1, 21))


def test_globalize_batches_remaps_story_task_and_local_dependency_refs():
    first = make_plan([
        {"id": 1, "text": "First approved requirement", "priority": "medium"},
    ])
    second = make_plan([
        {"id": 2, "text": "Second approved requirement", "priority": "medium"},
    ])

    first.tasks[0].depends_on = []

    stories, tasks, task_batch = agent2._globalize_batches([first, second])

    assert [item["ref"] for item in stories] == ["S1", "S2"]
    assert [item["ref"] for item in tasks] == ["T1", "T2"]
    assert [item["story_ref"] for item in tasks] == ["S1", "S2"]
    assert task_batch == {"T1": "0", "T2": "1"}


def test_reconciliation_adds_cross_batch_edge_and_returns_usage(monkeypatch):
    tasks = [
        {
            "ref": "T1",
            "story_ref": "S1",
            "title": "Create booking API",
            "depends_on": [],
        },
        {
            "ref": "T2",
            "story_ref": "S2",
            "title": "Connect booking interface",
            "depends_on": [],
        },
    ]
    task_batch = {"T1": "0", "T2": "1"}

    parsed = agent2._DependencyReconciliation(
        edges=[
            agent2._DependencyEdge(
                predecessor="T1",
                successor="T2",
            )
        ]
    )

    fake_result = SimpleNamespace(
        parsed=parsed,
        value=parsed,
        usage=SimpleNamespace(input_tokens=7, output_tokens=3),
        attempts=1,
    )

    def fake_structured_call(**kwargs):
        assert kwargs["schema"] is agent2._DependencyReconciliation
        return fake_result

    monkeypatch.setattr(agent2, "structured_call", fake_structured_call)

    result = agent2._reconcile_dependencies(
        model=object(),
        stories=[],
        tasks=tasks,
        task_batch=task_batch,
        max_tokens=512,
    )

    assert tasks[1]["depends_on"] == ["T1"]
    assert result.usage.input_tokens == 7
    assert result.usage.output_tokens == 3


def test_generate_plan_aggregates_batch_and_reconciliation_usage(monkeypatch):
    requirements = [
        {"id": 1, "type": "functional", "text": "Users can book appointments", "priority": "medium"},
        {"id": 2, "type": "functional", "text": "Users can cancel appointments", "priority": "medium"},
    ]

    batch_plan = make_plan(requirements)
    reconciliation = agent2._DependencyReconciliation(edges=[])

    def fake_structured_call(**kwargs):
        if kwargs["schema"] is PlanningOutput:
            return SimpleNamespace(
                parsed=batch_plan,
                value=batch_plan,
                raw_text="{}",
                usage=SimpleNamespace(input_tokens=10, output_tokens=20),
                attempts=1,
            )

        if kwargs["schema"] is agent2._DependencyReconciliation:
            return SimpleNamespace(
                parsed=reconciliation,
                value=reconciliation,
                raw_text="{}",
                usage=SimpleNamespace(input_tokens=3, output_tokens=5),
                attempts=1,
            )

        raise AssertionError(f"Unexpected schema: {kwargs['schema']}")

    captured = {}

    def fake_run_structured(**kwargs):
        captured["reserve_input_tokens"] = kwargs["reserve_input_tokens"]
        captured["reserve_output_tokens"] = kwargs["reserve_output_tokens"]
        captured["max_attempts"] = kwargs["max_attempts"]

        result = kwargs["call"](
            model=object(),
            messages=kwargs["messages"],
            schema=kwargs["schema"],
            max_attempts=kwargs["max_attempts"],
            max_tokens=agent2.settings.llm_max_output_tokens,
        )
        captured["result"] = result

        return SimpleNamespace(
            parsed=result.parsed,
            run_id=123,
        )

    monkeypatch.setattr(agent2, "structured_call", fake_structured_call)
    monkeypatch.setattr(agent2, "run_structured", fake_run_structured)

    result = agent2.generate_plan(
        project_id=1,
        job_id=55,
        requirements=requirements,
    )

    aggregate = captured["result"]

    assert result.run_id == 123
    assert len(result.parsed.stories) == 2
    assert len(result.parsed.tasks) == 2
    assert aggregate.usage.input_tokens == 13
    assert aggregate.usage.output_tokens == 25
    assert aggregate.attempts == 2
    assert captured["reserve_input_tokens"] > 0
    assert captured["reserve_output_tokens"] > 0
    assert captured["max_attempts"] == (
        len(agent2._batches(requirements, agent2.BATCH_REQUIREMENTS))
        * agent2.BATCH_CORRECTION_PASSES + 1
    )


def test_reservation_for_a_real_size_plan_fits_the_job_budget(monkeypatch):
    requirements = [
        {"id": i, "type": "functional", "text": f"Approved requirement number {i}", "priority": "medium"}
        for i in range(1, 20)
    ]
    captured = {}

    def fake_run_structured(**kwargs):
        captured["reserve_input_tokens"] = kwargs["reserve_input_tokens"]
        captured["reserve_output_tokens"] = kwargs["reserve_output_tokens"]
        return SimpleNamespace(parsed=make_plan(requirements), run_id=123)

    monkeypatch.setattr(agent2, "run_structured", fake_run_structured)

    agent2.generate_plan(project_id=1, requirements=requirements)

    reserved = captured["reserve_input_tokens"] + captured["reserve_output_tokens"]
    assert reserved <= agent2.settings.max_tokens_per_job
    assert reserved > 30_000  # still covers every batch and the reconciliation call


def test_batch_is_retried_when_a_requirement_has_no_story(monkeypatch):
    requirements = [
        {"id": 1, "type": "functional", "text": "Users can book appointments", "priority": "medium"},
        {"id": 2, "type": "functional", "text": "Users can cancel appointments", "priority": "medium"},
        {"id": 3, "type": "functional", "text": "Users can reschedule appointments", "priority": "medium"},
    ]
    complete = make_plan(requirements)
    incomplete = make_plan(requirements[:2])
    reconciliation = agent2._DependencyReconciliation(edges=[])
    planning_calls = {"count": 0}

    def fake_structured_call(**kwargs):
        if kwargs["schema"] is PlanningOutput:
            planning_calls["count"] += 1
            plan = incomplete if planning_calls["count"] == 1 else complete
            return SimpleNamespace(
                parsed=plan,
                value=plan,
                raw_text=plan.model_dump_json(),
                usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                attempts=1,
            )

        if kwargs["schema"] is agent2._DependencyReconciliation:
            return SimpleNamespace(
                parsed=reconciliation,
                value=reconciliation,
                raw_text="{}",
                usage=SimpleNamespace(input_tokens=3, output_tokens=1),
                attempts=1,
            )

        raise AssertionError(f"Unexpected schema: {kwargs['schema']}")

    def fake_run_structured(**kwargs):
        result = kwargs["call"](
            model=object(),
            messages=kwargs["messages"],
            schema=kwargs["schema"],
            max_attempts=kwargs["max_attempts"],
            max_tokens=agent2.settings.llm_max_output_tokens,
        )
        return SimpleNamespace(parsed=result.parsed, run_id=123)

    monkeypatch.setattr(agent2, "structured_call", fake_structured_call)
    monkeypatch.setattr(agent2, "run_structured", fake_run_structured)

    result = agent2.generate_plan(project_id=1, requirements=requirements)

    assert planning_calls["count"] == 2
    assert [story.requirement_id for story in result.parsed.stories] == [1, 2, 3]


def test_reconciliation_rejects_unknown_task_reference(monkeypatch):
    tasks = [
        {
            "ref": "T1",
            "story_ref": "S1",
            "title": "Create booking API",
            "depends_on": [],
        },
        {
            "ref": "T2",
            "story_ref": "S2",
            "title": "Connect booking interface",
            "depends_on": [],
        },
    ]

    parsed = agent2._DependencyReconciliation(
        edges=[
            agent2._DependencyEdge(
                predecessor="T999",
                successor="T2",
            )
        ]
    )

    monkeypatch.setattr(
        agent2,
        "structured_call",
        lambda **kwargs: SimpleNamespace(
            parsed=parsed,
            value=parsed,
            usage=SimpleNamespace(input_tokens=1, output_tokens=1),
            attempts=1,
        ),
    )

    with pytest.raises(agent2.PlanQualityError, match="unknown task reference") as caught:
        agent2._reconcile_dependencies(
            model=object(),
            stories=[],
            tasks=tasks,
            task_batch={"T1": "0", "T2": "1"},
            max_tokens=512,
        )

    assert caught.value.usage.input_tokens == 1
    assert caught.value.usage.output_tokens == 1
    assert caught.value.attempts == 1

"""M3 contracts validate plans and run results before agent work begins."""

import pytest
from pydantic import ValidationError

from agents.models import (
    FailureType,
    Plan,
    PlanStep,
    RunBudget,
    RunResult,
    RunStatus,
    StepRecord,
    Usage,
    Verdict,
)


def test_plan_accepts_only_prior_dependencies():
    plan = Plan(
        steps=[
            PlanStep(id="s1", description="Find price"),
            PlanStep(id="s2", description="Multiply price", depends_on=["s1"]),
        ]
    )

    assert plan.steps[1].depends_on == ["s1"]


@pytest.mark.parametrize(
    "steps",
    [
        [PlanStep(id="s1", description="one"), PlanStep(id="s1", description="two")],
        [
            PlanStep(id="s1", description="one", depends_on=["s2"]),
            PlanStep(id="s2", description="two"),
        ],
        [],
    ],
)
def test_plan_rejects_duplicate_forward_or_empty_steps(steps):
    with pytest.raises(ValidationError):
        Plan(steps=steps)


def test_verdict_requires_valid_confidence_and_choice():
    assert Verdict(verdict="accept", confidence=0.8).verdict == "accept"
    with pytest.raises(ValidationError):
        Verdict(verdict="accept", confidence=1.1)
    with pytest.raises(ValidationError):
        Verdict(verdict="maybe", confidence=0.5)


def test_run_budget_defaults_match_spec():
    budget = RunBudget()

    assert budget.max_wall_seconds == 90
    assert budget.max_llm_calls == 25
    assert budget.max_tool_calls == 15
    assert budget.max_total_tokens == 40_000
    assert budget.max_revisions_per_step == 1
    assert budget.max_plan_steps == 8


def test_run_result_contract_accepts_success_and_failure():
    usage = Usage(
        llm_calls=2,
        tool_calls=0,
        tokens_in=10,
        tokens_out=8,
        cost_usd=None,
        wall_seconds=0.5,
    )
    step = StepRecord(
        id="s1",
        description="answer",
        status="done",
        result_summary="done",
        tool_calls=[],
        revisions=0,
        verdict=Verdict(verdict="accept", confidence=0.9),
    )

    result = RunResult(
        run_id="run-1",
        trace_id="trace-1",
        mode="full",
        status=RunStatus.SUCCESS,
        failure_type=None,
        answer="done",
        answerable=True,
        confidence=0.9,
        steps=[step],
        usage=usage,
    )
    failed = result.model_copy(
        update={"status": RunStatus.FAILED, "failure_type": FailureType.PLAN_INVALID}
    )

    assert result.status is RunStatus.SUCCESS
    assert failed.failure_type is FailureType.PLAN_INVALID

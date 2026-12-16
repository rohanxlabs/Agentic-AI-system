"""B2 repro: accepted steps must not be executed again on later iterations."""

import pytest


@pytest.mark.asyncio
async def test_accepted_two_step_plan_runs_each_step_once(manager_factory):
    manager, llm = manager_factory()

    events = [
        event async for event in manager.run_streaming("complete a two-step goal")
    ]
    executor_prompts = [
        prompt
        for prompt in llm.prompts
        if "Execute the task below with maximum quality" in prompt
    ]
    final_answer = events[-1]["data"]["result"]["answer"]

    assert len(executor_prompts) == 2
    assert final_answer.count("RESULT-OF[step 1]") == 1
    assert final_answer.count("RESULT-OF[step 2]") == 1

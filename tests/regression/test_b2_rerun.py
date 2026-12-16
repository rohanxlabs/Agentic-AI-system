"""B2 repro: accepted steps must not be executed again on later iterations."""

import pytest


@pytest.mark.xfail(strict=True, reason="B2: fixed in M3")
def test_accepted_two_step_plan_runs_each_step_once(manager_factory):
    manager, llm = manager_factory()

    events = list(manager.run_streaming("complete a two-step goal"))
    executor_prompts = [
        prompt
        for prompt in llm.prompts
        if "Execute the task below with maximum quality." in prompt
    ]
    final_answer = next(
        event["result"] for event in events if event["type"] == "complete"
    )

    assert len(executor_prompts) == 2
    assert final_answer.count("RESULT-OF[step 1]") == 1
    assert final_answer.count("RESULT-OF[step 2]") == 1

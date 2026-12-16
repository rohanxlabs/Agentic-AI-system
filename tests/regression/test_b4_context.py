"""B4 repro: dependent execution prompts must include prior step results."""

import pytest


@pytest.mark.xfail(strict=True, reason="B4: fixed in M3")
def test_second_step_prompt_contains_first_step_result(manager_factory):
    manager, llm = manager_factory()

    list(manager.run_streaming("use the first result in the second step"))
    executor_prompts = [
        prompt
        for prompt in llm.prompts
        if "Execute the task below with maximum quality." in prompt
    ]

    assert "RESULT-OF[step 1]" in executor_prompts[1]

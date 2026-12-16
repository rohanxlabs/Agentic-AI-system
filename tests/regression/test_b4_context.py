"""B4 repro: dependent execution prompts must include prior step results."""

import pytest


@pytest.mark.asyncio
async def test_second_step_prompt_contains_first_step_result(manager_factory):
    manager, llm = manager_factory()

    async for _event in manager.run_streaming(
        "use the first result in the second step"
    ):
        pass
    executor_prompts = [
        prompt
        for prompt in llm.prompts
        if "Execute the task below with maximum quality" in prompt
    ]

    assert "RESULT-OF[step 1]" in executor_prompts[1]

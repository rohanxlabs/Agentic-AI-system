"""B3 repro: critique negations must trigger revision, not substring acceptance."""

import pytest


@pytest.mark.parametrize(
    "critique",
    [
        "insufficient and not acceptable",
        "unacceptable: missing the price",
        "not satisfactory",
        "Wrong. Fix.",
    ],
)
@pytest.mark.asyncio
async def test_negative_critique_causes_revision(manager_factory, critique):
    manager, llm = manager_factory(plan="1. Step one", critique=critique)

    async for _event in manager.run_streaming("review this result"):
        pass

    assert any(
        "Improve the result using this critique." in prompt for prompt in llm.prompts
    )

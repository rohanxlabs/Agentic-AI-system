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
@pytest.mark.xfail(strict=True, reason="B3: fixed in M3")
def test_negative_critique_causes_revision(manager_factory, critique):
    manager, llm = manager_factory(plan="1. Step one", critique=critique)

    list(manager.run_streaming("review this result"))

    assert any(
        "Improve the result using this critique." in prompt for prompt in llm.prompts
    )

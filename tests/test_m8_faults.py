"""M8 deterministic fault-injector regressions."""

import random

import pytest

from reliability.faults import FaultConfig, FaultKind, FaultyTool
from agents.manager import AgentManager
from agents.models import RunBudget
from llm.base import DEFAULT_MODEL, LLMResponse, ToolCallRequest
from llm.fake import ScriptedLLM
from tools.result import ToolErrorType, ToolResult


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        (FaultKind.RATE_LIMITED, ToolErrorType.RATE_LIMITED),
        (FaultKind.UPSTREAM_ERROR, ToolErrorType.UPSTREAM),
    ],
)
@pytest.mark.asyncio
async def test_fault_injector_returns_typed_retriable_fault(kind, expected):
    async def inner():
        return ToolResult(ok=True, content="12")

    faulty = FaultyTool(
        inner,
        FaultConfig(rate=1, fault_mix={kind: 1}),
        random.Random(7),
    )
    result = await faulty(timeout_s=0.01)
    assert not result.ok
    assert result.error_type is expected


@pytest.mark.asyncio
async def test_timeout_fault_returns_typed_failure_without_sleeping():
    async def inner():
        return ToolResult(ok=True, content="12")

    faulty = FaultyTool(
        inner,
        FaultConfig(rate=1, fault_mix={FaultKind.TIMEOUT: 1}, timeout_overrun_s=0.02),
        random.Random(2),
    )
    result = await faulty(timeout_s=0.01)
    assert not result.ok
    assert result.error_type is ToolErrorType.TIMEOUT


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        (FaultKind.MALFORMED, '{"rows":[truncated'),
        (FaultKind.WRONG_BUT_VALID, "11"),
    ],
)
@pytest.mark.asyncio
async def test_malformed_and_wrong_but_valid_faults_are_deterministic(kind, expected):
    async def inner():
        return ToolResult(ok=True, content="10")

    faulty = FaultyTool(
        inner,
        FaultConfig(rate=1, fault_mix={kind: 1}),
        random.Random(9),
    )
    result = await faulty(tool_name="calculator", timeout_s=0.1)
    assert result.ok
    assert result.content == expected


@pytest.mark.asyncio
async def test_fault_schedule_repeats_for_same_seed():
    async def inner():
        return ToolResult(ok=True, content="1")

    async def sequence(seed):
        injector = FaultyTool(
            inner,
            FaultConfig(rate=0.5),
            random.Random(seed),
        )
        return [(await injector(timeout_s=0.01)).error_type for _ in range(20)]

    assert await sequence(17) == await sequence(17)
    assert await sequence(17) != await sequence(18)


@pytest.mark.asyncio
async def test_agent_manager_applies_faults_to_scripted_tool_calls():
    llm = ScriptedLLM(
        [
            LLMResponse(
                text=None,
                model=DEFAULT_MODEL,
                tool_calls=[
                    ToolCallRequest(
                        id="fault-call",
                        name="calculator",
                        raw_arguments='{"expression":"1+1"}',
                        parsed_arguments={"expression": "1+1"},
                    )
                ],
            ),
            LLMResponse(text="tool response", model=DEFAULT_MODEL),
            LLMResponse(
                text='{"answer":"2","answerable":true,"confidence":0.8}',
                model=DEFAULT_MODEL,
            ),
        ]
    )
    manager = AgentManager(
        llm,
        mode="plain",
        reliability=False,
        fault_rate=1,
        fault_seed=7,
        fault_mix={FaultKind.TIMEOUT: 1},
        budget=RunBudget(per_tool_timeout_s=0.01),
    )
    result = await manager.run("calculate two", allowed_tools=["calculator"])
    tool_result = result.steps[0].tool_calls[0].result
    assert result.usage.tool_calls == 1
    assert tool_result.error_type is ToolErrorType.TIMEOUT
    assert manager.injected_fault_counts[FaultKind.TIMEOUT.value] >= 1

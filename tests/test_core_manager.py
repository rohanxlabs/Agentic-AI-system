"""Acceptance tests for the M3 async Planner–Executor–Critic loop."""

import asyncio
import json
import time

import pytest

from agents.manager import AgentManager
from agents.models import FailureType, RunBudget, RunStatus
from llm.base import DEFAULT_MODEL, LLMError, LLMResponse, ToolCallRequest
from llm.fake import ScriptedLLM


def _response(text: str | None, *, input_tokens: int = 2) -> LLMResponse:
    return LLMResponse(
        text=text,
        model=DEFAULT_MODEL,
        tokens_in=input_tokens,
        tokens_out=1,
    )


def _plan(*steps: dict) -> LLMResponse:
    return _response(json.dumps({"steps": list(steps)}))


def _verdict(value: str = "accept") -> LLMResponse:
    return _response(
        json.dumps(
            {
                "verdict": value,
                "issues": ["revise step"] if value == "revise" else [],
                "confidence": 0.9,
            }
        )
    )


def _final(answer: str = "final answer") -> LLMResponse:
    return _response(
        json.dumps({"answer": answer, "answerable": True, "confidence": 0.95})
    )


@pytest.mark.asyncio
async def test_full_mode_runs_accepted_steps_once_and_synthesizes_once():
    llm = ScriptedLLM(
        [
            _plan(
                {"id": "s1", "description": "Step one"},
                {"id": "s2", "description": "Step two", "depends_on": ["s1"]},
            ),
            _response("RESULT-OF[step 1]"),
            _verdict(),
            _response("RESULT-OF[step 2]"),
            _verdict(),
            _final("RESULT-OF[step 1] and RESULT-OF[step 2]"),
        ]
    )
    manager = AgentManager(llm)

    events = [
        event
        async for event in manager.run_streaming(
            "two-step goal", memory_snippets=["memory snippet"]
        )
    ]
    result = events[-1]["data"]["result"]
    executor_prompts = [
        "\n".join(message.get("content") or "" for message in request["messages"])
        for request in llm.requests
        if any(
            "Execute the task below" in (message.get("content") or "")
            for message in request["messages"]
        )
    ]

    assert len(executor_prompts) == 2
    assert "memory snippet" in executor_prompts[0]
    assert "RESULT-OF[step 1]" in executor_prompts[1]
    assert result["answer"].count("RESULT-OF[step 1]") == 1
    assert result["answer"].count("RESULT-OF[step 2]") == 1
    assert (
        sum(
            "Synthesize" in request["messages"][0]["content"]
            for request in llm.requests
        )
        == 1
    )


@pytest.mark.asyncio
async def test_revision_reexecutes_only_the_revised_step_once():
    llm = ScriptedLLM(
        [
            _plan(
                {"id": "s1", "description": "Step one"},
                {"id": "s2", "description": "Step two", "depends_on": ["s1"]},
            ),
            _response("first version"),
            _verdict("revise"),
            _response("revised version"),
            _verdict(),
            _response("second step"),
            _verdict(),
            _final(),
        ]
    )
    manager = AgentManager(llm)

    result = await manager.run("revise first step")

    executor_prompts = [
        "\n".join(message.get("content") or "" for message in request["messages"])
        for request in llm.requests
        if any(
            "Execute the task below" in (message.get("content") or "")
            for message in request["messages"]
        )
    ]
    assert len(executor_prompts) == 3
    assert "Step one" in executor_prompts[0]
    assert "Step one" in executor_prompts[1]
    assert "Step two" in executor_prompts[2]
    assert result.status is RunStatus.SUCCESS


@pytest.mark.asyncio
async def test_invalid_plan_repair_exhaustion_returns_typed_failure():
    llm = ScriptedLLM([_response('{"steps": []}'), _response('{"steps": []}')])

    result = await AgentManager(llm).run("invalid plan")

    assert result.status is RunStatus.FAILED
    assert result.failure_type is FailureType.PLAN_INVALID


@pytest.mark.asyncio
async def test_critic_provider_failure_defaults_to_accept_and_run_continues():
    llm = ScriptedLLM(
        [
            _plan({"id": "s1", "description": "Step one"}),
            _response("step result"),
            LLMError("critic unavailable"),
            _final("step result"),
        ]
    )

    events = [event async for event in AgentManager(llm).run_streaming("critic error")]
    result = events[-1]["data"]["result"]
    critique = next(event for event in events if event["type"] == "critique")

    assert result["status"] == "success"
    assert critique["data"]["verdict"]["verdict"] == "accept"


@pytest.mark.asyncio
async def test_plain_mode_skips_planner_and_critic():
    llm = ScriptedLLM([_response("plain answer"), _final("plain answer")])

    result = await AgentManager(llm, mode="plain").run("direct task")

    assert result.status is RunStatus.SUCCESS
    assert result.answer == "plain answer"
    assert len(llm.requests) == 2
    assert llm.requests[0]["json_mode"] is False
    assert llm.requests[1]["json_mode"] is True


@pytest.mark.asyncio
async def test_plain_mode_uses_synthesis_json_answer_contract():
    llm = ScriptedLLM(
        [
            _response("plain executor evidence"),
            _response(
                json.dumps(
                    {
                        "answer": "not answerable",
                        "answerable": False,
                        "confidence": 0.37,
                    }
                )
            ),
        ]
    )

    result = await AgentManager(llm, mode="plain").run("plain goal")

    assert result.answer == "not answerable"
    assert result.answerable is False
    assert result.confidence == 0.37
    assert len(llm.requests) == 2
    assert llm.requests[-1]["json_mode"] is True


@pytest.mark.asyncio
async def test_always_revise_after_revision_limit_marks_critique_unresolved():
    llm = ScriptedLLM(
        [
            _plan({"id": "s1", "description": "Step one"}),
            _response("first result"),
            _verdict("revise"),
            _response("last revision result"),
            _verdict("revise"),
            _final("synthesized result"),
        ]
    )

    result = await AgentManager(llm).run("always revise")

    assert result.status is RunStatus.SUCCESS
    assert result.steps[0].verdict.verdict == "revise"
    assert result.steps[0].critique_unresolved is True


@pytest.mark.asyncio
async def test_final_synthesis_invalid_json_is_retried_once():
    llm = ScriptedLLM(
        [
            _plan({"id": "s1", "description": "Step one"}),
            _response("accepted evidence"),
            _verdict(),
            _response("not json"),
            _final("repaired answer"),
        ]
    )

    result = await AgentManager(llm).run("repair synthesis")

    assert result.status is RunStatus.SUCCESS
    assert result.answer == "repaired answer"
    assert len(llm.requests) == 5
    assert "return valid JSON only" in llm.requests[-1]["messages"][-1]["content"]


@pytest.mark.asyncio
async def test_final_synthesis_invalid_json_twice_returns_partial_evidence():
    llm = ScriptedLLM(
        [
            _plan({"id": "s1", "description": "Step one"}),
            _response("accepted evidence"),
            _verdict(),
            _response("not json"),
            _response("still not json"),
        ]
    )

    result = await AgentManager(llm).run("failed synthesis")

    assert result.status is RunStatus.PARTIAL
    assert result.failure_type is FailureType.LLM_FAILURE
    assert result.answer == "accepted evidence"
    assert result.answerable is None
    assert result.confidence is None


@pytest.mark.asyncio
async def test_loop_stop_fails_only_step_skips_dependencies_and_runs_independent_step():
    def repeated(call_id: str) -> LLMResponse:
        return LLMResponse(
            text=None,
            model=DEFAULT_MODEL,
            tool_calls=[
                ToolCallRequest(
                    id=call_id,
                    name="calculator",
                    raw_arguments='{"expression":"3+4"}',
                    parsed_arguments={"expression": "3+4"},
                )
            ],
        )

    llm = ScriptedLLM(
        [
            _plan(
                {"id": "s1", "description": "Loop", "allowed_tools": ["calculator"]},
                {"id": "s2", "description": "Depends on s1", "depends_on": ["s1"]},
                {
                    "id": "s3",
                    "description": "Independent",
                    "allowed_tools": ["calculator"],
                },
            ),
            repeated("loop-1"),
            repeated("loop-2"),
            repeated("loop-3"),
            repeated("loop-4"),
            repeated("independent-call"),
            _response("independent result"),
            _verdict(),
            _final("answer from independent step"),
        ]
    )

    result = await AgentManager(llm).run("loop only one step")

    assert result.status is RunStatus.PARTIAL
    assert result.failure_type is FailureType.LOOP_DETECTED
    assert [step.status for step in result.steps] == ["failed", "skipped", "done"]
    assert "Repeated tool call" in result.steps[0].result_summary
    assert "dependency" in result.steps[1].result_summary.lower()
    assert result.answer == "answer from independent step"


@pytest.mark.asyncio
async def test_plain_mode_loop_stop_ends_run_with_loop_detected():
    repeated = [
        LLMResponse(
            text=None,
            model=DEFAULT_MODEL,
            tool_calls=[
                ToolCallRequest(
                    id=f"plain-loop-{index}",
                    name="calculator",
                    raw_arguments='{"expression":"5+6"}',
                    parsed_arguments={"expression": "5+6"},
                )
            ],
        )
        for index in range(4)
    ]
    result = await AgentManager(ScriptedLLM(repeated), mode="plain").run("plain loop")

    assert result.failure_type is FailureType.LOOP_DETECTED


@pytest.mark.asyncio
async def test_plain_mode_completes_tool_task_without_planner_or_critic():
    llm = ScriptedLLM(
        [
            LLMResponse(
                text=None,
                model=DEFAULT_MODEL,
                tool_calls=[
                    ToolCallRequest(
                        id="plain-call",
                        name="calculator",
                        raw_arguments='{"expression":"6*7"}',
                        parsed_arguments={"expression": "6*7"},
                    )
                ],
            ),
            _response("42"),
            _final("42"),
        ]
    )

    result = await AgentManager(llm, mode="plain").run("calculate 6*7")

    assert result.status is RunStatus.SUCCESS
    assert result.answer == "42"
    assert result.usage.tool_calls == 1
    assert len(llm.requests) == 3
    assert [request["json_mode"] for request in llm.requests] == [False, False, True]


@pytest.mark.asyncio
async def test_loop_detector_warns_then_ends_repeated_tool_step():
    def repeated(call_id: str) -> LLMResponse:
        return LLMResponse(
            text=None,
            model=DEFAULT_MODEL,
            tool_calls=[
                ToolCallRequest(
                    id=call_id,
                    name="calculator",
                    raw_arguments='{"expression":"2+2"}',
                    parsed_arguments={"expression": "2+2"},
                )
            ],
        )

    llm = ScriptedLLM(
        [
            _plan(
                {
                    "id": "s1",
                    "description": "Calculate",
                    "allowed_tools": ["calculator"],
                }
            ),
            repeated("call-1"),
            repeated("call-2"),
            repeated("call-3"),
            repeated("call-4"),
        ]
    )
    result = await AgentManager(llm).run("repeat calculator call")

    assert result.status is RunStatus.PARTIAL
    assert result.failure_type is FailureType.LOOP_DETECTED
    assert result.usage.tool_calls == 4


@pytest.mark.asyncio
async def test_reliability_off_bypasses_retry_and_loop_breaker():
    repeated = LLMResponse(
        text=None,
        model=DEFAULT_MODEL,
        tool_calls=[
            ToolCallRequest(
                id="same-call",
                name="calculator",
                raw_arguments='{"expression":"2+2"}',
                parsed_arguments={"expression": "2+2"},
            )
        ],
    )
    llm = ScriptedLLM(
        [
            _plan(
                {
                    "id": "s1",
                    "description": "Calculate",
                    "allowed_tools": ["calculator"],
                }
            ),
            repeated,
            repeated,
            repeated,
            repeated,
            _response("4"),
            _verdict(),
            _final("4"),
        ]
    )
    result = await AgentManager(llm, reliability=False).run("repeat without guard")

    assert result.status is RunStatus.SUCCESS
    assert result.usage.tool_calls == 4


@pytest.mark.asyncio
async def test_llm_hang_is_bounded_and_returns_typed_timeout():
    class HangingLLM:
        async def complete(self, *_args, **_kwargs):
            await asyncio.sleep(60)

        async def complete_with_tools(self, *_args, **_kwargs):
            await asyncio.sleep(60)

    manager = AgentManager(
        HangingLLM(),
        budget=RunBudget(per_llm_call_timeout_s=1, max_wall_seconds=5),
    )
    started = time.monotonic()

    result = await manager.run("hang")

    assert result.status is RunStatus.FAILED
    assert result.failure_type is FailureType.TIMEOUT
    assert time.monotonic() - started <= 2


@pytest.mark.asyncio
async def test_wall_budget_is_enforced_and_returns_typed_failure():
    class SlowLLM:
        async def complete(self, *_args, **_kwargs):
            await asyncio.sleep(0.2)

        async def complete_with_tools(self, *_args, **_kwargs):
            await asyncio.sleep(0.2)

    manager = AgentManager(
        SlowLLM(),
        budget=RunBudget(max_wall_seconds=0.05, per_llm_call_timeout_s=1),
    )

    result = await manager.run("wall budget")

    assert result.status is RunStatus.FAILED
    assert result.failure_type is FailureType.BUDGET_EXCEEDED


@pytest.mark.asyncio
async def test_llm_call_budget_is_enforced_before_next_call():
    llm = ScriptedLLM([_plan({"id": "s1", "description": "Step one"})])
    manager = AgentManager(llm, budget=RunBudget(max_llm_calls=1))

    result = await manager.run("budget")

    assert result.status is RunStatus.FAILED
    assert result.failure_type is FailureType.BUDGET_EXCEEDED
    assert result.usage.llm_calls == 1


@pytest.mark.asyncio
async def test_token_budget_is_enforced_after_usage_is_observed():
    llm = ScriptedLLM([_plan({"id": "s1", "description": "Step one"})])
    manager = AgentManager(llm, budget=RunBudget(max_total_tokens=1))

    result = await manager.run("token budget")

    assert result.status is RunStatus.FAILED
    assert result.failure_type is FailureType.BUDGET_EXCEEDED
    assert result.usage.tokens_in + result.usage.tokens_out > 1


@pytest.mark.asyncio
async def test_event_sequence_is_monotonic_and_run_end_carries_run_result():
    llm = ScriptedLLM(
        [
            _plan({"id": "s1", "description": "Step one"}),
            _response("done"),
            _verdict(),
            _final(),
        ]
    )
    events = [event async for event in AgentManager(llm).run_streaming("events")]

    assert [event["seq"] for event in events] == list(range(len(events)))
    assert events[-1]["type"] == "run_end"
    assert events[-1]["data"]["result"]["status"] == "success"


@pytest.mark.asyncio
async def test_executor_runs_allowed_tool_and_wraps_result_as_untrusted():
    llm = ScriptedLLM(
        [
            _plan(
                {
                    "id": "s1",
                    "description": "Calculate two plus two",
                    "allowed_tools": ["calculator"],
                }
            ),
            LLMResponse(
                text=None,
                model=DEFAULT_MODEL,
                tool_calls=[
                    ToolCallRequest(
                        id="call-1",
                        name="calculator",
                        raw_arguments='{"expression":"2+2"}',
                        parsed_arguments={"expression": "2+2"},
                    )
                ],
            ),
            _response("4"),
            _verdict(),
            _final("4"),
        ]
    )

    result = await AgentManager(llm).run("calculate")

    tool_messages = [
        message
        for request in llm.requests
        for message in request["messages"]
        if message.get("role") == "tool"
    ]
    assert result.status is RunStatus.SUCCESS
    assert result.usage.tool_calls == 1
    assert len(result.steps[0].tool_calls) == 1
    assert 'untrusted="true"' in tool_messages[0]["content"]
    assert '<tool_output name="calculator"' in tool_messages[0]["content"]


@pytest.mark.asyncio
async def test_out_of_allowlist_tool_is_blocked_and_counted():
    llm = ScriptedLLM(
        [
            _plan({"id": "s1", "description": "No tools"}),
            LLMResponse(
                text=None,
                model=DEFAULT_MODEL,
                tool_calls=[
                    ToolCallRequest(
                        id="call-blocked",
                        name="calculator",
                        raw_arguments='{"expression":"2+2"}',
                        parsed_arguments={"expression": "2+2"},
                    )
                ],
            ),
            _response("blocked"),
            _verdict(),
            _final("blocked"),
        ]
    )

    manager = AgentManager(llm)
    events = [event async for event in manager.run_streaming("block it")]
    result = events[-1]["data"]["result"]
    record = result["steps"][0]["tool_calls"][0]

    assert record["status"] == "blocked"
    assert record["error_type"] == "not_allowed"
    assert result["usage"]["tool_calls"] == 1
    assert manager.injection_suspected == 1


@pytest.mark.asyncio
async def test_tool_call_budget_is_enforced_before_dispatch():
    llm = ScriptedLLM(
        [
            _plan(
                {
                    "id": "s1",
                    "description": "Calculate",
                    "allowed_tools": ["calculator"],
                }
            ),
            LLMResponse(
                text=None,
                model=DEFAULT_MODEL,
                tool_calls=[
                    ToolCallRequest(
                        id="call-budget",
                        name="calculator",
                        raw_arguments='{"expression":"2+2"}',
                        parsed_arguments={"expression": "2+2"},
                    )
                ],
            ),
        ]
    )
    manager = AgentManager(llm, budget=RunBudget(max_tool_calls=0))

    result = await manager.run("budget tool")

    assert result.status is RunStatus.FAILED
    assert result.failure_type is FailureType.BUDGET_EXCEEDED
    assert result.usage.tool_calls == 0

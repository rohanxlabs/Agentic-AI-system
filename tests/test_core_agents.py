"""Unit tests for the async M3 planner and critic boundaries."""

import json

import pytest

from agents.critic import Critic
from agents.models import Plan, Verdict
from agents.planner import PlanInvalidError, Planner
from llm.base import DEFAULT_MODEL, LLMResponse
from llm.fake import ScriptedLLM


def _response(text: str) -> LLMResponse:
    return LLMResponse(text=text, model=DEFAULT_MODEL)


@pytest.mark.asyncio
async def test_planner_returns_validated_json_plan():
    payload = {"steps": [{"id": "s1", "description": "Find answer"}]}
    llm = ScriptedLLM([_response(json.dumps(payload))])

    plan = await Planner(llm, tool_names={"calculator"}).create_plan("answer")

    assert isinstance(plan, Plan)
    assert llm.requests[0]["json_mode"] is True
    assert plan.steps[0].description == "Find answer"


@pytest.mark.asyncio
async def test_planner_prompt_limits_steps_to_real_dependencies():
    payload = {"steps": [{"id": "s1", "description": "Find answer"}]}
    llm = ScriptedLLM([_response(json.dumps(payload))])

    await Planner(llm, tool_names={"calculator", "sql_query"}).create_plan(
        "Count Pune orders, then calculate 10% of that count."
    )

    prompt = llm.requests[0]["messages"][0]["content"].lower()
    assert "single tool call or simple arithmetic" in prompt
    assert "do not create separate steps for" in prompt
    assert "requires a value produced by an earlier tool step" in prompt


@pytest.mark.asyncio
async def test_planner_repairs_invalid_json_once():
    payload = {
        "steps": [{"id": "s1", "description": "Find", "allowed_tools": ["unknown"]}]
    }
    fixed = {"steps": [{"id": "s1", "description": "Find"}]}
    llm = ScriptedLLM([_response(json.dumps(payload)), _response(json.dumps(fixed))])

    plan = await Planner(llm, tool_names={"calculator"}).create_plan("answer")

    assert plan.steps[0].allowed_tools == []
    assert len(llm.requests) == 2
    assert "validation error" in llm.requests[1]["messages"][0]["content"].lower()


@pytest.mark.asyncio
async def test_planner_fails_after_one_unsuccessful_repair():
    invalid = _response('{"steps": []}')
    llm = ScriptedLLM([invalid, invalid])

    with pytest.raises(PlanInvalidError):
        await Planner(llm).create_plan("answer")

    assert len(llm.requests) == 2


@pytest.mark.asyncio
async def test_critic_repairs_parse_once_and_returns_verdict():
    llm = ScriptedLLM(
        [
            _response("not json"),
            _response(
                '{"verdict":"revise","issues":["missing price"],"confidence":0.8}'
            ),
        ]
    )
    critic = Critic(llm)

    verdict = await critic.critique(goal="goal", step="s1", result="partial")

    assert verdict == Verdict(
        verdict="revise", issues=["missing price"], confidence=0.8
    )
    assert len(llm.requests) == 2
    assert llm.requests[0]["json_mode"] is True


@pytest.mark.asyncio
async def test_critic_parse_failure_defaults_to_accept_and_is_counted():
    llm = ScriptedLLM([_response("bad"), _response("still bad")])
    critic = Critic(llm)

    verdict = await critic.critique(goal="goal", step="s1", result="answer")

    assert verdict.verdict == "accept"
    assert critic.parse_error_count == 1

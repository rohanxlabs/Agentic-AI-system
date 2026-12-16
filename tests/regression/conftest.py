"""Async scripted LLM fixture shared by core-loop defect regressions."""

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agents.manager import AgentManager
from llm.base import DEFAULT_MODEL, LLMResponse


class RecordingLLM:
    """Respond deterministically to the new structured async agent prompts."""

    def __init__(self, *, plan="1. Step one\n2. Step two", critique="No issues"):
        self.plan_text = plan
        self.critique_text = critique
        self.prompts: list[str] = []
        self.results: list[str] = []
        self.requests: list[dict] = []

    async def complete(self, messages, *, json_mode=False, timeout_s=None):
        prompt = "\n\n".join(str(message.get("content") or "") for message in messages)
        self.prompts.append(prompt)
        self.requests.append(
            {"method": "complete", "messages": messages, "json_mode": json_mode}
        )
        if "Create a concise execution plan" in prompt:
            steps = []
            for index, description in enumerate(_parse_plan(self.plan_text), start=1):
                steps.append(
                    {
                        "id": f"s{index}",
                        "description": description,
                        "depends_on": [f"s{index - 1}"] if index > 1 else [],
                    }
                )
            return _response(json.dumps({"steps": steps}))
        if "Review the result" in prompt:
            revise = any(
                phrase in self.critique_text.lower()
                for phrase in (
                    "not acceptable",
                    "unacceptable",
                    "not satisfactory",
                    "wrong",
                )
            )
            return _response(
                json.dumps(
                    {
                        "verdict": "revise" if revise else "accept",
                        "issues": [self.critique_text] if revise else [],
                        "confidence": 0.9,
                    }
                )
            )
        if "Synthesize the accepted step results" in prompt:
            return _response(
                json.dumps(
                    {
                        "answer": "\n\n".join(self.results),
                        "answerable": True,
                        "confidence": 0.9,
                    }
                )
            )
        if "Execute the task below" in prompt:
            if "Improve the result using this critique." in prompt:
                result = "REVISED RESULT"
            elif "Step one" in prompt:
                result = "RESULT-OF[step 1]"
            elif "Step two" in prompt:
                result = "RESULT-OF[step 2]"
            else:
                result = "RESULT-OF[task]"
            self.results.append(result)
            return _response(result)
        return _response("stub response")

    async def complete_with_tools(self, messages, tools, *, timeout_s=None):
        return await self.complete(messages, timeout_s=timeout_s)


def _response(text: str) -> LLMResponse:
    return LLMResponse(text=text, model=DEFAULT_MODEL)


def _parse_plan(plan: str) -> list[str]:
    steps = []
    for line in plan.splitlines():
        match = re.match(r"^\s*(?:\d+[.)]\s*|[-*]\s*)(.+)$", line)
        if match:
            steps.append(match.group(1).strip())
    return steps or [plan]


@pytest.fixture
def manager_factory():
    """Build the real async manager around the deterministic fake LLM."""

    def build(*, llm=None, plan="1. Step one\n2. Step two", critique="No issues"):
        fake = llm or RecordingLLM(plan=plan, critique=critique)
        manager = AgentManager(fake)
        return manager, fake

    return build

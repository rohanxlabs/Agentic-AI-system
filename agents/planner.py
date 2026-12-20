"""JSON planner that validates plans and performs one repair attempt."""

import json
from collections.abc import Iterable

from pydantic import ValidationError

from agents.models import Plan
from llm.base import LLMClient
from tools.tool_registry import get_enabled_tool_names


class PlanInvalidError(ValueError):
    """Raised after the initial plan and its single repair both fail."""


class Planner:
    """Create a bounded, schema-validated plan through an async LLM client."""

    def __init__(
        self,
        llm: LLMClient,
        *,
        tool_names: Iterable[str] | None = None,
        max_steps: int = 8,
    ) -> None:
        if not 1 <= max_steps <= 8:
            raise ValueError("max_steps must be between 1 and 8")
        self.llm = llm
        self.tool_names = (
            set(tool_names) if tool_names is not None else get_enabled_tool_names()
        )
        self.max_steps = max_steps

    async def create_plan(self, goal: str, *, timeout_s: float | None = None) -> Plan:
        """Ask for JSON plan output, repair it once, then fail explicitly."""
        original_prompt = (
            "Create a concise execution plan for the goal. Return only a JSON object "
            'with shape {"steps":[{"id":"s1","description":"...",'
            '"depends_on":[],"allowed_tools":[]}]} . Step IDs must be unique; '
            "dependencies may name only earlier steps; allowed_tools must name "
            f"available tools: {sorted(self.tool_names)}. Use 1 to {self.max_steps} steps.\n\n"
            "Use a single step for a single tool call or simple arithmetic. Do not "
            "create separate steps for searching, restating evidence, checking work, "
            "or formatting the final answer. Split the plan only when a later step "
            "requires a value produced by an earlier tool step; represent that data "
            "dependency explicitly. Keep each step focused on the needed tool work.\n\n"
            f"Goal:\n{goal}"
        )
        prompt = original_prompt
        last_error: Exception | None = None
        for attempt in range(2):
            response = await self.llm.complete(
                [{"role": "user", "content": prompt}],
                json_mode=True,
                timeout_s=timeout_s,
            )
            try:
                if response.text is None:
                    raise ValueError("planner returned empty text")
                plan = Plan.model_validate(json.loads(response.text))
                if len(plan.steps) > self.max_steps:
                    raise ValueError(
                        f"plan has {len(plan.steps)} steps; maximum is {self.max_steps}"
                    )
                self._validate_tool_names(plan)
                return plan
            except (
                json.JSONDecodeError,
                ValidationError,
                ValueError,
                TypeError,
            ) as exc:
                last_error = exc
                prompt = (
                    "Your previous plan failed validation. Return corrected JSON only. "
                    f"Validation error: {exc}\n\nOriginal request:\n{original_prompt}"
                )
                if attempt == 0:
                    continue

        raise PlanInvalidError(f"plan remained invalid after one repair: {last_error}")

    def _validate_tool_names(self, plan: Plan) -> None:
        for step in plan.steps:
            unknown = set(step.allowed_tools) - self.tool_names
            if unknown:
                raise ValueError(
                    f"step {step.id} names unknown tools: {', '.join(sorted(unknown))}"
                )

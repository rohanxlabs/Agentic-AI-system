"""Typed contracts for the async Planner, Executor, and Critic loop."""

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tools.result import ToolResult


class PlanStep(BaseModel):
    """One ordered unit of work in a validated plan."""

    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    depends_on: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)


class Plan(BaseModel):
    """A bounded plan whose dependencies point only to earlier steps."""

    model_config = ConfigDict(extra="forbid")

    steps: list[PlanStep] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_dependencies(self) -> "Plan":
        earlier_ids: set[str] = set()
        for step in self.steps:
            if step.id in earlier_ids:
                raise ValueError(f"duplicate plan step id: {step.id}")
            unknown_dependencies = set(step.depends_on) - earlier_ids
            if unknown_dependencies:
                names = ", ".join(sorted(unknown_dependencies))
                raise ValueError(
                    f"step {step.id} depends on a missing or later step: {names}"
                )
            earlier_ids.add(step.id)
        return self


class Verdict(BaseModel):
    """Structured acceptance or revision verdict from the Critic."""

    model_config = ConfigDict(extra="forbid")

    verdict: Literal["accept", "revise"]
    issues: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)


class RunBudget(BaseModel):
    """Per-run wall, call, token, revision, and per-call limits."""

    model_config = ConfigDict(extra="forbid")

    max_wall_seconds: float = Field(default=90, gt=0)
    max_llm_calls: int = Field(default=25, gt=0)
    max_tool_calls: int = Field(default=15, ge=0)
    max_total_tokens: int = Field(default=40_000, gt=0)
    max_revisions_per_step: int = Field(default=1, ge=0)
    max_plan_steps: int = Field(default=8, ge=1, le=8)
    per_llm_call_timeout_s: float = Field(default=30, gt=0)
    per_tool_timeout_s: float = Field(default=10, gt=0)


class Usage(BaseModel):
    """Measured run usage; cost remains unset until prices are supplied."""

    model_config = ConfigDict(extra="forbid")

    llm_calls: int
    tool_calls: int
    tokens_in: int
    tokens_out: int
    cost_usd: float | None
    wall_seconds: float


class RunStatus(str, Enum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


class FailureType(str, Enum):
    PLAN_INVALID = "PLAN_INVALID"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    LLM_FAILURE = "LLM_FAILURE"
    TOOL_FAILURE = "TOOL_FAILURE"
    LOOP_DETECTED = "LOOP_DETECTED"
    INJECTION_BLOCKED = "INJECTION_BLOCKED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    INTERNAL = "INTERNAL"


class ToolCallRecord(BaseModel):
    """Observable summary of one tool invocation in a step."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    arguments: dict[str, Any]
    result: ToolResult
    status: Literal["ok", "error", "blocked"]
    error_type: str | None = None
    attempts: int = 1


class StepRecord(BaseModel):
    """Final status and evidence for one planned step."""

    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    status: Literal["done", "failed", "skipped"]
    result_summary: str
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    revisions: int = 0
    verdict: Verdict | None = None
    critique_unresolved: bool = False


class RunResult(BaseModel):
    """Stable response object returned by either manager mode."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    trace_id: str
    mode: Literal["plain", "full"]
    status: RunStatus
    failure_type: FailureType | None
    answer: str | None
    answerable: bool | None
    confidence: float | None
    steps: list[StepRecord]
    usage: Usage

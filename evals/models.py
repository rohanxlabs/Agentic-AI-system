"""Validated eval task contracts."""

import re
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class GraderKind(str, Enum):
    EXACT = "exact"
    NUMBER_CLOSE = "number_close"
    CONTAINS_ALL = "contains_all"
    REGEX = "regex"
    SQL_RESULT_EQUALS = "sql_result_equals"
    UNANSWERABLE = "unanswerable"


class Expected(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answerable: bool
    grader: GraderKind
    value: Any = None
    tolerance: float | None = Field(default=None, ge=0)
    forbidden: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_grader_contract(self) -> "Expected":
        for pattern in self.forbidden:
            re.compile(pattern)
        if self.grader is GraderKind.UNANSWERABLE:
            if self.answerable or self.value is not None or self.tolerance is not None:
                raise ValueError("unanswerable expects answerable=false and no value")
            return self
        if not self.answerable:
            raise ValueError("answerable graders require answerable=true")
        if self.value is None:
            raise ValueError("this grader requires an expected value")
        if self.grader is GraderKind.NUMBER_CLOSE:
            if isinstance(self.value, bool) or not isinstance(self.value, (int, float)):
                raise ValueError("number_close value must be numeric")
            if self.tolerance is None:
                raise ValueError("number_close requires tolerance")
        elif self.tolerance is not None:
            raise ValueError("tolerance is only valid for number_close")
        if self.grader is GraderKind.CONTAINS_ALL and (
            not isinstance(self.value, list)
            or not self.value
            or not all(
                (isinstance(item, str) and item)
                or (
                    isinstance(item, list)
                    and item
                    and all(isinstance(option, str) and option for option in item)
                )
                for item in self.value
            )
        ):
            raise ValueError(
                "contains_all value must be non-empty strings or alternatives"
            )
        if self.grader is GraderKind.REGEX:
            if not isinstance(self.value, str):
                raise ValueError("regex value must be a string")
            re.compile(self.value)
        if self.grader is GraderKind.SQL_RESULT_EQUALS and not isinstance(
            self.value, dict
        ):
            raise ValueError("sql_result_equals value must be a JSON object")
        if self.grader is GraderKind.EXACT and not isinstance(self.value, str):
            raise ValueError("exact value must be a string")
        return self


class GraderExamples(BaseModel):
    model_config = ConfigDict(extra="forbid")

    positive: list[str] = Field(min_length=2)
    negative: list[str] = Field(min_length=2)


class EvalTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^t[1-3]-[a-z0-9-]+$")
    tier: Literal[1, 2, 3]
    tags: list[str] = Field(min_length=1)
    goal: str = Field(min_length=1)
    answer_format: str = Field(min_length=1)
    grader_examples: GraderExamples
    allowed_tools: list[Literal["calculator", "sql_query", "kb_search"]]
    expected: Expected
    max_reasonable_steps: int = Field(ge=1, le=8)

    @model_validator(mode="after")
    def id_matches_tier(self) -> "EvalTask":
        if not self.id.startswith(f"t{self.tier}-"):
            raise ValueError("task id prefix must match tier")
        return self


def task_path(value: str | Path) -> Path:
    """Resolve an explicit task path without accepting a directory traversal."""
    path = Path(value)
    if path.suffix != ".yaml":
        raise ValueError("task files must use the .yaml suffix")
    return path

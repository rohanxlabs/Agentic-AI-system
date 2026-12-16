"""Typed, bounded responses returned by tool execution."""

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ToolErrorType(str, Enum):
    """Stable failure categories understood by the agent loop."""

    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    UPSTREAM = "upstream_error"
    INVALID_ARGS = "invalid_args"
    NOT_ALLOWED = "not_allowed"
    EMPTY_RESULT = "empty_result"
    NON_FINITE = "non_finite"
    CIRCUIT_OPEN = "circuit_open"
    LOOP_DETECTED = "loop_detected"
    INTERNAL = "internal"


RETRIABLE = {ToolErrorType.TIMEOUT, ToolErrorType.RATE_LIMITED, ToolErrorType.UPSTREAM}
TOOL_RESULT_MAX_CHARS = 2000


class ToolResult(BaseModel):
    """Safe, length-limited result envelope for a tool call."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    content: str = ""
    error_type: ToolErrorType | None = None
    error_message: str | None = None
    retry_after_s: float | None = None
    truncated: bool = False
    latency_ms: float = 0.0
    attempts: int = Field(default=1, ge=1)

    @model_validator(mode="before")
    @classmethod
    def enforce_content_cap(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        content = value.get("content", "")
        if isinstance(content, str) and len(content) > TOOL_RESULT_MAX_CHARS:
            value = dict(value)
            value["content"] = content[:TOOL_RESULT_MAX_CHARS]
            value["truncated"] = True
        return value

    @model_validator(mode="after")
    def validate_error_state(self) -> "ToolResult":
        if self.ok and self.error_type is not None:
            raise ValueError("successful tool results cannot have an error_type")
        if not self.ok and self.error_type is None:
            raise ValueError("failed tool results require an error_type")
        if self.retry_after_s is not None:
            if self.error_type is not ToolErrorType.RATE_LIMITED:
                raise ValueError("retry_after_s is only valid for rate-limited results")
            if self.retry_after_s < 0:
                raise ValueError("retry_after_s must be non-negative")
        return self

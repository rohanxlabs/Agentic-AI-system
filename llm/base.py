"""Shared typed contracts for language-model clients."""

from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_MODEL = "llama-3.1-8b-instant"


class ToolCallRequest(BaseModel):
    """A model-requested tool call, including its provider correlation ID."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    raw_arguments: str
    parsed_arguments: dict[str, Any] | None = None


class LLMResponse(BaseModel):
    """Normalized response and usage information from an LLM provider."""

    model_config = ConfigDict(extra="forbid")

    text: str | None
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: float = 0.0
    model: str


class LLMError(Exception):
    """Base class for errors returned by an LLM client."""


class LLMTimeout(LLMError):
    """The provider request exceeded its configured timeout."""


class LLMRateLimited(LLMError):
    """The provider returned HTTP 429 after retry handling."""

    def __init__(
        self,
        retry_after_s: float | None = None,
        message: str = "LLM provider rate limited the request",
    ) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


class LLMBadResponse(LLMError):
    """The provider returned a response that cannot be normalized safely."""


class LLMClient(Protocol):
    """Async interface used by agent roles and deterministic test clients."""

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        json_mode: bool = False,
        timeout_s: float | None = None,
    ) -> LLMResponse: ...

    async def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        timeout_s: float | None = None,
    ) -> LLMResponse: ...

"""Deterministic async LLM fake for tests and offline experiments."""

import asyncio
import copy
from collections import deque
from collections.abc import Iterable
from typing import Any

from llm.base import DEFAULT_MODEL, LLMError, LLMResponse, LLMTimeout


class ScriptedLLM:
    """Return queued responses or errors while recording each request."""

    def __init__(
        self,
        responses: Iterable[LLMResponse | BaseException],
        *,
        model: str = DEFAULT_MODEL,
        temperature: float = 0.3,
        delay_s: float = 0.0,
    ) -> None:
        if delay_s < 0:
            raise ValueError("delay_s cannot be negative")
        self._responses = deque(responses)
        self.model = model
        self.temperature = temperature
        self.delay_s = delay_s
        self.requests: list[dict[str, Any]] = []

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        json_mode: bool = False,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        """Return the next scripted response for a text completion."""
        self.requests.append(
            {
                "method": "complete",
                "model": self.model,
                "messages": copy.deepcopy(messages),
                "tools": None,
                "temperature": self.temperature,
                "json_mode": json_mode,
                "timeout_s": timeout_s,
            }
        )
        return await self._next_response(timeout_s)

    async def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        """Return the next scripted response for a tool completion."""
        self.requests.append(
            {
                "method": "complete_with_tools",
                "model": self.model,
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "temperature": self.temperature,
                "json_mode": False,
                "timeout_s": timeout_s,
            }
        )
        return await self._next_response(timeout_s)

    async def _next_response(self, timeout_s: float | None) -> LLMResponse:
        try:
            if timeout_s is None:
                await asyncio.sleep(self.delay_s)
            else:
                async with asyncio.timeout(timeout_s):
                    await asyncio.sleep(self.delay_s)
        except TimeoutError as exc:
            raise LLMTimeout(f"Scripted LLM exceeded {timeout_s:g} seconds") from exc

        if not self._responses:
            raise LLMError("Scripted LLM has no queued response")
        response = self._responses.popleft()
        if isinstance(response, BaseException):
            raise response
        if not isinstance(response, LLMResponse):
            raise TypeError(
                "ScriptedLLM responses must be LLMResponse instances or errors"
            )
        return response

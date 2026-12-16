"""Async Groq implementation of the shared LLM client contract."""

import asyncio
import json
import os
import random
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from dotenv import load_dotenv
from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncGroq,
    RateLimitError,
)

from llm.base import (
    LLMError,
    LLMRateLimited,
    LLMResponse,
    LLMBadResponse,
    LLMTimeout,
    ToolCallRequest,
    DEFAULT_MODEL,
)


class GroqLLMClient:
    """Async Groq client with bounded calls and explicit retry behavior.

    ``timeout_s`` is one total logical-call budget covering every attempt and
    retry sleep. Each attempt receives the remaining budget divided by the
    remaining attempts, so with three attempts the first receives one third.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_s: float = 30.0,
        retry_attempts: int = 3,
        retry_base_s: float = 0.5,
        retry_cap_s: float = 4.0,
        *,
        client: Any | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        uniform: Callable[[float, float], float] = random.uniform,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if retry_attempts < 1:
            raise ValueError("retry_attempts must be at least one")
        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        if retry_base_s < 0 or retry_cap_s < 0:
            raise ValueError("retry delays cannot be negative")

        if client is None:
            # Resolve .env values at construction time, never during import.
            load_dotenv()
        self.model: str = model or os.getenv("MODEL_NAME") or DEFAULT_MODEL
        self.temperature = (
            temperature
            if temperature is not None
            else float(os.getenv("TEMPERATURE", "0.3"))
        )
        self.max_tokens = (
            max_tokens
            if max_tokens is not None
            else int(os.getenv("MAX_TOKENS", "2048"))
        )
        self.timeout_s = timeout_s
        self.retry_attempts = retry_attempts
        self.retry_base_s = retry_base_s
        self.retry_cap_s = retry_cap_s
        self._sleep = sleep
        self._uniform = uniform
        self._clock = clock

        if client is None:
            selected_key = (
                api_key if api_key is not None else os.getenv("GROQ_API_KEY", "")
            )
            if not selected_key:
                raise ValueError("GROQ_API_KEY is required to create a Groq client")
            self._client = AsyncGroq(api_key=selected_key, max_retries=0)
        else:
            self._client = client

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        json_mode: bool = False,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        """Request a text completion, optionally requiring JSON output."""
        params: dict[str, Any] = {
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if json_mode:
            params["response_format"] = {"type": "json_object"}
        return await self._complete(params, timeout_s)

    async def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        """Request a completion with native function calling enabled."""
        params: dict[str, Any] = {
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        return await self._complete(params, timeout_s)

    async def _complete(
        self, params: dict[str, Any], timeout_s: float | None
    ) -> LLMResponse:
        request_timeout = self.timeout_s if timeout_s is None else timeout_s
        if request_timeout <= 0:
            raise LLMTimeout("LLM request timed out before it started")

        started_at = self._clock()

        async def send_request(attempt_timeout_s: float) -> Any:
            return await self._client.chat.completions.create(
                model=self.model,
                timeout=attempt_timeout_s,
                **params,
            )

        try:
            async with asyncio.timeout(request_timeout):
                provider_response = await self._request_with_retries(
                    send_request, request_timeout
                )
        except TimeoutError as exc:
            raise LLMTimeout(
                f"LLM request exceeded {request_timeout:g} seconds"
            ) from exc

        latency_ms = max(0.0, (self._clock() - started_at) * 1000)
        return self._normalize_response(provider_response, latency_ms)

    async def _request_with_retries(
        self,
        send_request: Callable[[float], Awaitable[Any]],
        timeout_s: float,
    ) -> Any:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s
        for attempt in range(self.retry_attempts):
            remaining_s = max(0.0, deadline - loop.time())
            if remaining_s <= 0:
                raise LLMTimeout("LLM request timed out before retries completed")
            attempt_timeout_s = remaining_s / (self.retry_attempts - attempt)
            try:
                async with asyncio.timeout(attempt_timeout_s):
                    return await send_request(attempt_timeout_s)
            except (
                RateLimitError,
                APIStatusError,
                APITimeoutError,
                APIConnectionError,
                TimeoutError,
            ) as exc:
                status = _status_code(exc)
                retry_after_s = _retry_after_seconds(exc)
                retriable = (
                    status == 429
                    or (status is not None and status >= 500)
                    or isinstance(exc, (APITimeoutError, TimeoutError))
                    or isinstance(exc, APIConnectionError)
                )
                if not retriable:
                    if status is not None:
                        raise LLMBadResponse(
                            f"Groq rejected the request with HTTP {status}"
                        ) from exc
                    raise LLMError("Groq request failed") from exc

                if attempt + 1 >= self.retry_attempts:
                    if status == 429:
                        raise LLMRateLimited(
                            retry_after_s,
                            "Groq rate limit persisted after retries",
                        ) from exc
                    if isinstance(exc, (APITimeoutError, TimeoutError)):
                        raise LLMTimeout(
                            "Groq request timed out after retries"
                        ) from exc
                    if isinstance(exc, APIConnectionError):
                        raise LLMError("Groq connection failed after retries") from exc
                    raise LLMError(
                        "Groq upstream request failed after retries"
                    ) from exc

                delay_s = retry_after_s
                if delay_s is None:
                    delay_cap = min(
                        self.retry_cap_s,
                        self.retry_base_s * (2**attempt),
                    )
                    delay_s = self._uniform(0.0, delay_cap)
                await self._sleep(max(0.0, delay_s))

        raise LLMError("Groq retry loop ended without a response")

    def _normalize_response(self, response: Any, latency_ms: float) -> LLMResponse:
        try:
            choice = response.choices[0]
            message = choice.message
        except (AttributeError, IndexError, TypeError) as exc:
            raise LLMBadResponse("Groq returned no completion choice") from exc

        tool_calls: list[ToolCallRequest] = []
        for provider_call in getattr(message, "tool_calls", None) or []:
            function = getattr(provider_call, "function", None)
            call_id = getattr(provider_call, "id", None)
            name = getattr(function, "name", None)
            raw_arguments = getattr(function, "arguments", None)
            if not isinstance(call_id, str) or not call_id or not isinstance(name, str):
                raise LLMBadResponse("Groq returned a tool call without an ID or name")
            if not isinstance(raw_arguments, str):
                raw_arguments = ""

            parsed_arguments = None
            try:
                candidate = json.loads(raw_arguments)
            except (json.JSONDecodeError, TypeError):
                candidate = None
            if isinstance(candidate, dict):
                parsed_arguments = candidate

            tool_calls.append(
                ToolCallRequest(
                    id=call_id,
                    name=name,
                    raw_arguments=raw_arguments,
                    parsed_arguments=parsed_arguments,
                )
            )

        usage = getattr(response, "usage", None)
        model_name = getattr(response, "model", None)
        if not isinstance(model_name, str) or not model_name:
            model_name = self.model
        text = getattr(message, "content", None)
        if text is not None and not isinstance(text, str):
            raise LLMBadResponse("Groq returned non-text message content")

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            tokens_in=int(getattr(usage, "prompt_tokens", 0) or 0),
            tokens_out=int(getattr(usage, "completion_tokens", 0) or 0),
            latency_ms=latency_ms,
            model=model_name,
        )


def _status_code(error: Exception) -> int | None:
    """Return an HTTP status from a provider exception when available."""
    status_code = getattr(error, "status_code", None)
    if isinstance(status_code, int):
        return status_code
    response = getattr(error, "response", None)
    response_status = getattr(response, "status_code", None)
    return response_status if isinstance(response_status, int) else None


def _retry_after_seconds(error: Exception) -> float | None:
    """Parse Retry-After as seconds or an HTTP date."""
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        try:
            retry_at = parsedate_to_datetime(str(value))
        except (TypeError, ValueError, OverflowError):
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())

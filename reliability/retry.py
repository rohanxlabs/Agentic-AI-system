"""Budget-aware retry for typed transient tool errors."""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable

from tools.result import RETRIABLE, ToolResult

ToolOperation = Callable[[], Awaitable[ToolResult]]


async def retry_tool(
    operation: ToolOperation,
    *,
    remaining_seconds: Callable[[], float],
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    jitter: Callable[[float], float] | None = None,
    max_retries: int = 2,
    base_delay_s: float = 0.5,
    max_delay_s: float = 4.0,
    clock: Callable[[], float] = time.monotonic,
) -> ToolResult:
    """Retry transient ToolResults up to two times with full jitter."""
    choose_jitter = jitter or (lambda upper: random.uniform(0.0, upper))
    started = clock()
    attempt = 0
    while True:
        attempt += 1
        result = await operation()
        if result.ok or result.error_type not in RETRIABLE or attempt > max_retries:
            return result.model_copy(
                update={
                    "attempts": attempt,
                    "latency_ms": max(result.latency_ms, (clock() - started) * 1000),
                }
            )
        remaining = remaining_seconds()
        if result.retry_after_s is not None:
            delay = result.retry_after_s
        else:
            upper = min(max_delay_s, base_delay_s * (2 ** (attempt - 1)))
            delay = max(0.0, choose_jitter(upper))
        if remaining <= 0 or delay > remaining:
            return result.model_copy(
                update={"attempts": attempt, "latency_ms": (clock() - started) * 1000}
            )
        await sleep(delay)

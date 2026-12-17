"""Deterministic unit tests for the switchable reliability components."""

import pytest

from reliability.breaker import CircuitBreaker
from reliability.budget import BudgetExceeded, BudgetGuard
from reliability.loops import LoopDetector
from reliability.retry import retry_tool
from tools.result import ToolErrorType, ToolResult


def test_breaker_opens_after_three_failures_and_half_opens_after_cooldown():
    now = [0.0]
    breaker = CircuitBreaker(clock=lambda: now[0], failure_threshold=3, cooldown_s=30)
    failure = ToolResult(ok=False, error_type=ToolErrorType.UPSTREAM)

    assert breaker.allow("calculator")
    for _ in range(3):
        breaker.record("calculator", failure)
    assert not breaker.allow("calculator")
    now[0] = 30.0
    assert breaker.allow("calculator")
    assert not breaker.allow("calculator")
    breaker.record("calculator", ToolResult(ok=True, content="ok"))
    assert breaker.allow("calculator")


@pytest.mark.parametrize(
    "error_type",
    [
        ToolErrorType.EMPTY_RESULT,
        ToolErrorType.INVALID_ARGS,
        ToolErrorType.NOT_ALLOWED,
        ToolErrorType.NON_FINITE,
        ToolErrorType.LOOP_DETECTED,
        ToolErrorType.CIRCUIT_OPEN,
    ],
)
def test_breaker_ignores_non_health_failures(error_type):
    breaker = CircuitBreaker(failure_threshold=3)
    for _ in range(3):
        breaker.record("calculator", ToolResult(ok=False, error_type=error_type))
    assert breaker.allow("calculator")


def test_breaker_neutral_failures_do_not_reset_health_failure_count():
    breaker = CircuitBreaker(failure_threshold=3)
    timeout = ToolResult(ok=False, error_type=ToolErrorType.TIMEOUT)
    breaker.record("calculator", timeout)
    breaker.record(
        "calculator", ToolResult(ok=False, error_type=ToolErrorType.EMPTY_RESULT)
    )
    breaker.record(
        "calculator", ToolResult(ok=False, error_type=ToolErrorType.INVALID_ARGS)
    )
    breaker.record("calculator", timeout)
    breaker.record(
        "calculator", ToolResult(ok=False, error_type=ToolErrorType.CIRCUIT_OPEN)
    )
    breaker.record("calculator", timeout)
    assert not breaker.allow("calculator")


def test_loop_detector_warns_on_third_identical_call_and_stops_on_fourth():
    detector = LoopDetector()
    args = {"expression": "2 + 2"}
    assert detector.observe("calculator", args) == "allow"
    assert detector.observe("calculator", args) == "allow"
    assert detector.observe("calculator", args) == "warn"
    assert detector.observe("calculator", args) == "stop"


@pytest.mark.asyncio
async def test_retry_retries_only_retriable_errors_and_records_attempts():
    calls = 0

    async def operation():
        nonlocal calls
        calls += 1
        if calls < 3:
            return ToolResult(ok=False, error_type=ToolErrorType.UPSTREAM)
        return ToolResult(ok=True, content="ok")

    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    result = await retry_tool(
        operation,
        remaining_seconds=lambda: 10,
        sleep=fake_sleep,
        jitter=lambda _upper: 0,
    )
    assert result.ok
    assert calls == 3
    assert result.attempts == 3
    assert sleeps == [0, 0]


@pytest.mark.asyncio
async def test_retry_does_not_retry_non_retriable_or_sleep_past_budget():
    calls = 0

    async def operation():
        nonlocal calls
        calls += 1
        return ToolResult(ok=False, error_type=ToolErrorType.INVALID_ARGS)

    result = await retry_tool(operation, remaining_seconds=lambda: 10)
    assert not result.ok
    assert calls == 1
    assert result.attempts == 1

    async def retriable():
        return ToolResult(ok=False, error_type=ToolErrorType.RATE_LIMITED)

    slept = False

    async def forbidden_sleep(_delay):
        nonlocal slept
        slept = True

    result = await retry_tool(
        retriable,
        remaining_seconds=lambda: 0.01,
        sleep=forbidden_sleep,
        jitter=lambda upper: upper,
    )
    assert not result.ok
    assert not slept


@pytest.mark.asyncio
async def test_retry_honors_retry_after_hint_using_fake_clock():
    now = [0.0]
    calls = 0
    delays = []

    async def operation():
        nonlocal calls
        calls += 1
        if calls == 1:
            return ToolResult(
                ok=False,
                error_type=ToolErrorType.RATE_LIMITED,
                retry_after_s=0.75,
            )
        return ToolResult(ok=True, content="ok")

    async def fake_sleep(delay):
        delays.append(delay)
        now[0] += delay

    result = await retry_tool(
        operation,
        remaining_seconds=lambda: 2 - now[0],
        sleep=fake_sleep,
        jitter=lambda _upper: 0,
        clock=lambda: now[0],
    )
    assert result.ok
    assert delays == [0.75]
    assert result.attempts == 2


@pytest.mark.asyncio
async def test_retry_after_larger_than_budget_returns_rate_limit_without_retry():
    calls = 0
    slept = False

    async def operation():
        nonlocal calls
        calls += 1
        return ToolResult(
            ok=False, error_type=ToolErrorType.RATE_LIMITED, retry_after_s=1.0
        )

    async def fake_sleep(_delay):
        nonlocal slept
        slept = True

    result = await retry_tool(
        operation,
        remaining_seconds=lambda: 0.5,
        sleep=fake_sleep,
        clock=lambda: 0,
    )
    assert not result.ok
    assert result.error_type is ToolErrorType.RATE_LIMITED
    assert calls == 1
    assert not slept


@pytest.mark.asyncio
async def test_retry_without_hint_uses_full_jitter_backoff():
    now = [0.0]
    calls = 0
    delays = []

    async def operation():
        nonlocal calls
        calls += 1
        if calls == 1:
            return ToolResult(ok=False, error_type=ToolErrorType.UPSTREAM)
        return ToolResult(ok=True, content="ok")

    async def fake_sleep(delay):
        delays.append(delay)
        now[0] += delay

    result = await retry_tool(
        operation,
        remaining_seconds=lambda: 2 - now[0],
        sleep=fake_sleep,
        jitter=lambda upper: upper / 2,
        clock=lambda: now[0],
        max_retries=1,
    )
    assert result.ok
    assert delays == [0.25]


def test_budget_guard_enforces_wall_and_call_limits():
    now = [0.0]
    guard = BudgetGuard(
        max_wall_seconds=2, max_llm_calls=1, max_tool_calls=1, clock=lambda: now[0]
    )
    assert guard.before_call(tool=False, timeout_s=1) == 1
    with pytest.raises(BudgetExceeded):
        guard.before_call(tool=False, timeout_s=1)
    assert guard.before_call(tool=True, timeout_s=1) == 1
    now[0] = 2
    with pytest.raises(BudgetExceeded):
        guard.before_call(tool=True, timeout_s=1)


def test_budget_guard_enforces_total_tokens():
    guard = BudgetGuard(max_total_tokens=3)
    guard.account_tokens(2, 1)
    with pytest.raises(BudgetExceeded):
        guard.account_tokens(1, 0)

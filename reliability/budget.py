"""Shared per-run wall, call, and token budget guard."""

import time
from collections.abc import Callable


class BudgetExceeded(RuntimeError):
    """Raised before starting work that would exceed a run budget."""


class BudgetGuard:
    def __init__(
        self,
        *,
        max_wall_seconds: float = 90,
        max_llm_calls: int = 25,
        max_tool_calls: int = 15,
        max_total_tokens: int = 40_000,
        clock: Callable[[], float] = time.monotonic,
        started_at: float | None = None,
    ) -> None:
        self.clock = clock
        self.started_at = clock() if started_at is None else started_at
        self.max_wall_seconds = max_wall_seconds
        self.max_llm_calls = max_llm_calls
        self.max_tool_calls = max_tool_calls
        self.max_total_tokens = max_total_tokens
        self.llm_calls = 0
        self.tool_calls = 0
        self.tokens_in = 0
        self.tokens_out = 0

    def remaining_wall(self) -> float:
        return self.max_wall_seconds - (self.clock() - self.started_at)

    def before_call(self, *, tool: bool, timeout_s: float) -> float:
        remaining = self.remaining_wall()
        if remaining <= 0:
            raise BudgetExceeded("wall-time budget exceeded")
        if tool:
            if self.tool_calls >= self.max_tool_calls:
                raise BudgetExceeded("tool-call budget exceeded")
            self.tool_calls += 1
        else:
            if self.llm_calls >= self.max_llm_calls:
                raise BudgetExceeded("LLM-call budget exceeded")
            if self.tokens_in + self.tokens_out >= self.max_total_tokens:
                raise BudgetExceeded("token budget exceeded")
            self.llm_calls += 1
        return min(timeout_s, remaining)

    def account_tokens(self, tokens_in: int, tokens_out: int) -> None:
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out
        if self.tokens_in + self.tokens_out > self.max_total_tokens:
            raise BudgetExceeded("token budget exceeded")

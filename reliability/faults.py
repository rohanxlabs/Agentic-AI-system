"""Seeded, one-fault-per-tool-call injection for controlled eval runs."""

import json
import math
import random
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum

from tools.result import ToolErrorType, ToolResult


class FaultKind(str, Enum):
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    UPSTREAM_ERROR = "upstream_error"
    MALFORMED = "malformed"
    WRONG_BUT_VALID = "wrong_but_valid"


DEFAULT_FAULT_MIX: dict[FaultKind, float] = {
    FaultKind.TIMEOUT: 0.30,
    FaultKind.RATE_LIMITED: 0.30,
    FaultKind.UPSTREAM_ERROR: 0.20,
    FaultKind.MALFORMED: 0.10,
    FaultKind.WRONG_BUT_VALID: 0.10,
}


@dataclass(frozen=True)
class FaultConfig:
    """Fault probability, weighted fault kinds, and timeout overrun."""

    rate: float
    fault_mix: dict[FaultKind, float] = field(
        default_factory=lambda: dict(DEFAULT_FAULT_MIX)
    )
    timeout_overrun_s: float = 0.05

    def __post_init__(self) -> None:
        if not 0 <= self.rate <= 1:
            raise ValueError("fault rate must be between zero and one")
        if self.timeout_overrun_s <= 0:
            raise ValueError("timeout overrun must be positive")
        if not self.fault_mix or any(weight < 0 for weight in self.fault_mix.values()):
            raise ValueError("fault mix weights must be non-negative and non-empty")
        if sum(self.fault_mix.values()) <= 0:
            raise ValueError("fault mix must have positive total weight")


class FaultyTool:
    """Wrap an async tool operation and inject at most one selected fault."""

    def __init__(
        self,
        inner: Callable[[], Awaitable[ToolResult]],
        cfg: FaultConfig,
        rng: random.Random,
    ) -> None:
        self.inner = inner
        self.cfg = cfg
        self.rng = rng
        self.faults_injected = 0
        self.fault_counts: dict[str, int] = {}

    async def __call__(self, *, tool_name: str = "", timeout_s: float) -> ToolResult:
        """Run the wrapped tool, applying no more than one configured fault."""
        kind = self._select_fault()
        if kind is None:
            return await self.inner()
        self.faults_injected += 1
        self.fault_counts[kind.value] = self.fault_counts.get(kind.value, 0) + 1
        if kind is FaultKind.TIMEOUT:
            return ToolResult(
                ok=False,
                error_type=ToolErrorType.TIMEOUT,
                error_message="Injected tool timeout",
            )
        if kind is FaultKind.RATE_LIMITED:
            return ToolResult(
                ok=False,
                error_type=ToolErrorType.RATE_LIMITED,
                error_message="Injected rate limit",
            )
        if kind is FaultKind.UPSTREAM_ERROR:
            return ToolResult(
                ok=False,
                error_type=ToolErrorType.UPSTREAM,
                error_message="Injected upstream failure",
            )
        result = await self.inner()
        if kind is FaultKind.MALFORMED:
            return ToolResult(
                ok=True,
                content='{"rows":[truncated',
                latency_ms=result.latency_ms,
                attempts=result.attempts,
            )
        content = _wrong_but_valid(result.content, tool_name)
        return ToolResult(
            ok=True,
            content=content,
            latency_ms=result.latency_ms,
            attempts=result.attempts,
        )

    def _select_fault(self) -> FaultKind | None:
        if self.rng.random() >= self.cfg.rate:
            return None
        total = sum(self.cfg.fault_mix.values())
        selected = self.rng.random() * total
        for kind, weight in self.cfg.fault_mix.items():
            selected -= weight
            if selected < 0:
                return kind
        return next(reversed(self.cfg.fault_mix))


def _wrong_but_valid(content: str, tool_name: str) -> str:
    """Alter one returned value while preserving plausible result syntax."""
    if tool_name == "sql_query":
        try:
            payload = json.loads(content)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
            for row in payload["rows"]:
                if isinstance(row, dict):
                    for name, value in row.items():
                        if isinstance(value, (int, float)) and not isinstance(
                            value, bool
                        ):
                            row[name] = _wrong_number(value)
                            return json.dumps(payload, ensure_ascii=False)
    match = re.search(r"-?\d+(?:\.\d+)?", content)
    if match:
        number = float(match.group())
        changed = _wrong_number(number)
        rendered = str(int(changed)) if changed.is_integer() else str(changed)
        return content[: match.start()] + rendered + content[match.end() :]
    if content:
        return f"{content} (stale value)"
    return "1"


def _wrong_number(value: int | float) -> float:
    candidate = float(value) * 1.1
    if math.isclose(candidate, float(value)):
        candidate = float(value) + 1
    return candidate

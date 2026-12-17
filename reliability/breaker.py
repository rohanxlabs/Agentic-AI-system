"""Per-tool circuit breaker with injectable monotonic time."""

import time
from dataclasses import dataclass
from typing import Callable

from tools.result import ToolErrorType, ToolResult


@dataclass
class _Circuit:
    failures: int = 0
    opened_at: float | None = None
    probe_in_flight: bool = False


class CircuitBreaker:
    """Open after repeated failures, allow one half-open probe after cooldown."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        failure_threshold: int = 3,
        cooldown_s: float = 30,
    ) -> None:
        self.clock = clock
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self._circuits: dict[str, _Circuit] = {}

    def allow(self, tool: str) -> bool:
        circuit = self._circuits.setdefault(tool, _Circuit())
        if circuit.opened_at is None:
            return True
        if self.clock() - circuit.opened_at < self.cooldown_s:
            return False
        if circuit.probe_in_flight:
            return False
        circuit.probe_in_flight = True
        return True

    def record(self, tool: str, result: ToolResult) -> None:
        circuit = self._circuits.setdefault(tool, _Circuit())
        if result.ok:
            circuit.failures = 0
            circuit.opened_at = None
            circuit.probe_in_flight = False
            return
        if result.error_type not in {
            ToolErrorType.TIMEOUT,
            ToolErrorType.RATE_LIMITED,
            ToolErrorType.UPSTREAM,
            ToolErrorType.INTERNAL,
        }:
            circuit.probe_in_flight = False
            return
        circuit.probe_in_flight = False
        circuit.failures += 1
        if circuit.failures >= self.failure_threshold:
            circuit.opened_at = self.clock()

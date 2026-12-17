"""Per-run detection for repeated identical tool calls."""

import json


class LoopDetectedError(RuntimeError):
    """Raised after the model repeats an identical call after its warning."""


class LoopDetector:
    """Warn on the third identical tool call and stop the next repeat."""

    def __init__(self) -> None:
        self._counts: dict[tuple[str, str, str], int] = {}

    def observe(
        self, tool: str, arguments: dict[str, object], *, step_id: str = ""
    ) -> str:
        canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
        key = (step_id, tool, canonical)
        count = self._counts.get(key, 0) + 1
        self._counts[key] = count
        if count == 3:
            return "warn"
        if count >= 4:
            return "stop"
        return "allow"

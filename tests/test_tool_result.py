"""M3 introduces the shared structured tool result contract."""

import pytest
from pydantic import ValidationError

from tools.result import ToolErrorType, ToolResult


def test_tool_result_defaults_and_success_invariants():
    result = ToolResult(ok=True, content="42")

    assert result.error_type is None
    assert result.attempts == 1
    assert result.content == "42"


def test_tool_result_caps_content_and_marks_truncation():
    result = ToolResult(ok=True, content="x" * 2500)

    assert len(result.content) == 2000
    assert result.truncated is True


@pytest.mark.parametrize(
    "payload",
    [
        {"ok": True, "error_type": ToolErrorType.UPSTREAM},
        {"ok": False},
    ],
)
def test_tool_result_rejects_inconsistent_error_state(payload):
    with pytest.raises(ValidationError):
        ToolResult(**payload)

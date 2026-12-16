"""B6 repro: tool failures and non-finite calculations need typed failure status."""

from tools.tool_registry import execute_tool
from tools.result import ToolErrorType, ToolResult
from tools import tool_registry


def test_search_outage_is_a_failed_tool_result(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "true")

    monkeypatch.setattr(
        tool_registry,
        "search",
        lambda _query: ToolResult(
            ok=False,
            error_type=ToolErrorType.UPSTREAM,
            error_message="simulated upstream outage",
        ),
    )
    result = execute_tool("web_search", {"query": "offline test"})

    assert result.ok is False
    assert result.error_type is ToolErrorType.UPSTREAM


def test_non_finite_calculation_is_a_failed_tool_result():
    result = execute_tool("calculator", {"expression": "10**308*10"})

    assert result.ok is False

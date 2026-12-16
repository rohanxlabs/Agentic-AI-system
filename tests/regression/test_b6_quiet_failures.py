"""B6 repro: tool failures and non-finite calculations need typed failure status."""

import pytest

from tools.tool_registry import execute_tool


@pytest.mark.xfail(strict=True, reason="B6: fixed in M4")
def test_search_outage_is_a_failed_tool_result(monkeypatch):
    def fail_search(_query):
        raise OSError("simulated upstream outage")

    monkeypatch.setattr("tools.tool_registry.search", fail_search)
    result = execute_tool("web_search", {"query": "offline test"})

    assert getattr(result, "ok", None) is False


@pytest.mark.xfail(strict=True, reason="B6: fixed in M4")
def test_non_finite_calculation_is_a_failed_tool_result():
    result = execute_tool("calculator", {"expression": "10**308*10"})

    assert getattr(result, "ok", None) is False

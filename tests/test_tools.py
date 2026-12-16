"""Tests for the tool system — no LLM calls, no network calls."""

from tools.calculator import calculate
from tools.tool_registry import (
    execute_tool,
    TOOL_ALLOWLIST,
    MAX_ARG_LENGTH,
    MAX_RESULT_LENGTH,
)


# ── Calculator ────────────────────────────────────────────────────────────────


class TestCalculator:
    def test_addition(self):
        assert calculate("2 + 2").content == "4"

    def test_subtraction(self):
        assert calculate("10 - 3").content == "7"

    def test_multiplication(self):
        assert calculate("6 * 7").content == "42"

    def test_division(self):
        assert calculate("10 / 4").content == "2.5"

    def test_integer_result(self):
        assert calculate("9 / 3").content == "3"

    def test_power(self):
        assert calculate("2 ** 10").content == "1024"

    def test_parentheses(self):
        assert calculate("(3 + 5) * 2").content == "16"

    def test_unary_minus(self):
        assert calculate("-5 + 10").content == "5"

    def test_chained(self):
        result = calculate("1 + 2 * 3 - 4 / 2")
        # Python evaluates: 1 + 6 - 2 = 5 (whole number)
        assert result.content == "5"

    def test_division_by_zero(self):
        result = calculate("1 / 0")
        assert not result.ok
        assert "zero" in (result.error_message or "").lower()

    def test_empty_expression(self):
        result = calculate("")
        assert not result.ok

    def test_whitespace_only(self):
        result = calculate("   ")
        assert not result.ok

    def test_invalid_syntax(self):
        result = calculate("2 ++ 2")
        assert not result.ok

    def test_no_function_calls(self):
        """AST evaluator must reject function calls."""
        result = calculate("abs(-5)")
        assert not result.ok

    def test_no_attribute_access(self):
        result = calculate("(1).__class__")
        assert not result.ok

    def test_no_import_injection(self):
        result = calculate('__import__("os").system("whoami")')
        assert not result.ok

    def test_string_constants_rejected(self):
        result = calculate('"hello"')
        assert not result.ok

    def test_large_number(self):
        result = calculate("999999 * 999999")
        assert result.content == "999998000001"


# ── Tool registry ─────────────────────────────────────────────────────────────


class TestToolRegistry:
    def test_allowlist_blocks_unknown_tool(self):
        result = execute_tool("shell_exec", {"cmd": "whoami"})
        assert not result.ok
        assert result.error_type.value == "not_allowed"

    def test_allowlist_blocks_exec(self):
        result = execute_tool("exec", {"code": "import os"})
        assert not result.ok

    def test_calculator_dispatched(self):
        result = execute_tool("calculator", {"expression": "2 + 2"})
        assert result.ok
        assert result.content == "4"

    def test_calculator_empty_expression(self):
        result = execute_tool("calculator", {"expression": ""})
        assert not result.ok

    def test_calculator_non_string_expression(self):
        result = execute_tool("calculator", {"expression": 42})
        assert not result.ok

    def test_calculator_missing_expression_key(self):
        result = execute_tool("calculator", {})
        assert not result.ok

    def test_web_search_empty_query(self):
        result = execute_tool("web_search", {"query": ""})
        assert not result.ok

    def test_web_search_non_string_query(self):
        result = execute_tool("web_search", {"query": 123})
        assert not result.ok

    def test_web_search_missing_query_key(self):
        result = execute_tool("web_search", {})
        assert not result.ok

    def test_arg_length_cap(self):
        """Arguments over the registered tool limit are rejected explicitly."""
        long_input = "x" * (MAX_ARG_LENGTH + 100)
        # calculator will fail on non-numeric input but must not raise an exception
        result = execute_tool("calculator", {"expression": long_input})
        assert not result.ok

    def test_result_length_cap(self, monkeypatch):
        """A pathologically large result must be truncated."""
        from dataclasses import replace

        from tools.result import ToolResult
        from tools import tool_registry

        huge = "A" * (MAX_RESULT_LENGTH + 500)
        specs = tuple(
            replace(
                spec,
                handler=lambda _value: ToolResult(ok=True, content=huge),
            )
            if spec.name == "calculator"
            else spec
            for spec in tool_registry._SPECS
        )
        monkeypatch.setattr(tool_registry, "_SPECS", specs)
        result = execute_tool("calculator", {"expression": "2 + 2"})
        assert len(result.content) == MAX_RESULT_LENGTH
        assert result.truncated

    def test_all_enabled_schema_tools_are_in_allowlist(self, monkeypatch):
        """Every tool with a schema must be in the allowlist."""
        from tools.tool_registry import get_tool_schemas

        monkeypatch.setenv("WEB_SEARCH_ENABLED", "true")
        for schema in get_tool_schemas(app_env="development"):
            name = schema["function"]["name"]
            assert name in TOOL_ALLOWLIST, (
                f"Tool '{name}' has schema but is not in allowlist"
            )


# ── Web search sanitiser ──────────────────────────────────────────────────────


class TestWebSearchSanitiser:
    def test_empty_query(self):
        from tools.web_search import search

        result = search("")
        assert not result.ok

    def test_whitespace_query(self):
        from tools.web_search import search

        result = search("   ")
        assert not result.ok

    def test_sanitise_helper_strips_control_chars(self):
        from tools.web_search import _sanitise

        dirty = "Hello\x00\x07World\x1f"
        clean = _sanitise(dirty, 100)
        assert "\x00" not in clean
        assert "\x07" not in clean
        assert "Hello" in clean
        assert "World" in clean

    def test_sanitise_helper_caps_length(self):
        from tools.web_search import _sanitise

        long_text = "A" * 300
        result = _sanitise(long_text, 50)
        assert len(result) <= 53  # 50 + "..."

    def test_sanitise_url_rejects_non_http(self):
        from tools.web_search import _sanitise_url

        assert _sanitise_url("javascript:alert(1)") == ""
        assert _sanitise_url("file:///etc/passwd") == ""
        assert _sanitise_url("ftp://example.com") == ""

    def test_sanitise_url_accepts_https(self):
        from tools.web_search import _sanitise_url

        url = "https://example.com/path"
        assert _sanitise_url(url) == url

    def test_sanitise_url_accepts_http(self):
        from tools.web_search import _sanitise_url

        url = "http://example.com"
        assert _sanitise_url(url) == url

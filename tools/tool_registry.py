"""Typed tool registry with per-environment enablement and safe dispatch."""

import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Callable

from tools.calculator import calculate
from tools.kb_search import search_kb
from tools.result import TOOL_RESULT_MAX_CHARS, ToolErrorType, ToolResult
from tools.sql_query import query_database
from tools.web_search import search

logger = logging.getLogger(__name__)
MAX_ARG_LENGTH = 512
MAX_RESULT_LENGTH = TOOL_RESULT_MAX_CHARS


@dataclass(frozen=True)
class ToolSpec:
    schema: dict[str, Any]
    handler: Callable[[Any], ToolResult]
    arg_name: str
    max_args_chars: int
    timeout_s: float
    live: bool

    @property
    def name(self) -> str:
        return str(self.schema["function"]["name"])


def _schema(
    name: str, description: str, argument: str, detail: str, limit: int
) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    argument: {
                        "type": "string",
                        "description": detail,
                        "maxLength": limit,
                    }
                },
                "required": [argument],
                "additionalProperties": False,
            },
        },
    }


_SPECS = (
    ToolSpec(
        _schema(
            "calculator",
            "Evaluate bounded arithmetic safely.",
            "expression",
            "Arithmetic expression",
            200,
        ),
        lambda value: calculate(value),
        "expression",
        200,
        2.0,
        False,
    ),
    ToolSpec(
        _schema(
            "sql_query",
            "Query the read-only fixture SQLite database. Tables: employees, products, orders, order_items.",
            "query",
            "One read-only SELECT statement",
            4000,
        ),
        lambda value: query_database(value),
        "query",
        4000,
        2.0,
        False,
    ),
    ToolSpec(
        _schema(
            "kb_search",
            "Search local knowledge-base documents with BM25.",
            "query",
            "Terms to search in the local KB",
            500,
        ),
        lambda value: search_kb(value),
        "query",
        500,
        2.0,
        False,
    ),
    ToolSpec(
        _schema(
            "web_search",
            "Demo-only live web search for current information.",
            "query",
            "Concise search query",
            200,
        ),
        lambda value: search(value),
        "query",
        200,
        10.0,
        True,
    ),
)

TOOL_ALLOWLIST = {spec.name for spec in _SPECS}


def get_enabled_tool_names(*, app_env: str | None = None) -> set[str]:
    """Return the tools available in this runtime environment."""
    environment = (
        app_env if app_env is not None else os.getenv("APP_ENV", "development")
    )
    web_search_enabled = os.getenv("WEB_SEARCH_ENABLED", "false").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    return {
        spec.name
        for spec in _SPECS
        if not (
            spec.live
            and (environment in {"test", "eval", "ci"} or not web_search_enabled)
        )
    }


def get_tool_schemas(*, app_env: str | None = None) -> list[dict[str, Any]]:
    """Return only provider-compatible JSON schemas for enabled tools."""
    enabled = get_enabled_tool_names(app_env=app_env)
    return [spec.schema for spec in _SPECS if spec.name in enabled]


def get_tool_specs(*, app_env: str | None = None) -> list[ToolSpec]:
    enabled = get_enabled_tool_names(app_env=app_env)
    return [spec for spec in _SPECS if spec.name in enabled]


def get_tool_spec(name: str) -> ToolSpec | None:
    """Look up an enabled tool's runtime metadata."""
    return next((spec for spec in get_tool_specs() if spec.name == name), None)


def execute_tool(name: str, arguments: dict[str, Any] | None) -> ToolResult:
    """Validate, dispatch, and normalize one registered tool invocation."""
    spec = next((candidate for candidate in _SPECS if candidate.name == name), None)
    if spec is None or name not in get_enabled_tool_names():
        return ToolResult(
            ok=False,
            error_type=ToolErrorType.NOT_ALLOWED,
            error_message=f"Tool {name!r} is not enabled",
        )
    if not isinstance(arguments, dict):
        return ToolResult(
            ok=False,
            error_type=ToolErrorType.INVALID_ARGS,
            error_message="tool arguments must be a JSON object",
        )
    if set(arguments) != {spec.arg_name}:
        return ToolResult(
            ok=False,
            error_type=ToolErrorType.INVALID_ARGS,
            error_message=f"tool arguments must contain only {spec.arg_name!r}",
        )
    value = arguments.get(spec.arg_name)
    if not isinstance(value, str):
        return ToolResult(
            ok=False,
            error_type=ToolErrorType.INVALID_ARGS,
            error_message=f"{spec.arg_name} must be a string",
        )
    if len(value) > spec.max_args_chars:
        return ToolResult(
            ok=False,
            error_type=ToolErrorType.INVALID_ARGS,
            error_message=f"{spec.arg_name} exceeds {spec.max_args_chars} characters",
        )
    started = time.monotonic()
    try:
        result = spec.handler(value)
        elapsed = (time.monotonic() - started) * 1000
        if not isinstance(result, ToolResult):
            return ToolResult(
                ok=False,
                error_type=ToolErrorType.INTERNAL,
                error_message="tool handler violated the ToolResult contract",
                latency_ms=elapsed,
            )
        if result.latency_ms == 0:
            result.latency_ms = elapsed
        return result
    except Exception:
        logger.exception("Tool handler failed: %s", name)
        return ToolResult(
            ok=False,
            error_type=ToolErrorType.INTERNAL,
            error_message="tool handler failed internally",
            latency_ms=(time.monotonic() - started) * 1000,
        )

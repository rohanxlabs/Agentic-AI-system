"""M4 tool and reliability contracts; all calls are local and deterministic."""

import sqlite3
import time
import json
import hashlib
from contextlib import closing

import pytest

from tools.result import ToolErrorType, ToolResult
from tools.tool_registry import execute_tool


@pytest.mark.parametrize(
    ("expression", "error"),
    [
        ("1/0", ToolErrorType.NON_FINITE),
        ("10**308*10", ToolErrorType.NON_FINITE),
        ("9**9**9", ToolErrorType.NON_FINITE),
        ("__import__('os')", ToolErrorType.INVALID_ARGS),
        ("x" * 5000, ToolErrorType.INVALID_ARGS),
        (42, ToolErrorType.INVALID_ARGS),
    ],
)
def test_calculator_hardening_returns_typed_errors(expression, error):
    started = time.monotonic()
    result = execute_tool("calculator", {"expression": expression})
    assert isinstance(result, ToolResult)
    assert not result.ok
    assert result.error_type is error
    assert time.monotonic() - started < 0.5


def test_calculator_non_finite_overflow_is_rejected():
    result = execute_tool("calculator", {"expression": "10**308*10"})
    assert result.error_type is ToolErrorType.NON_FINITE


@pytest.mark.parametrize(
    "query",
    [
        "DROP TABLE employees",
        "INSERT INTO employees VALUES (1)",
        "UPDATE employees SET name='x'",
        "ATTACH DATABASE 'x' AS x",
        "PRAGMA query_only=OFF",
        "SELECT 1; SELECT 2",
        "WITH changed AS (INSERT INTO employees VALUES (1) RETURNING id) SELECT * FROM changed",
    ],
)
def test_sql_rejects_writes_and_multiple_statements(query):
    result = execute_tool("sql_query", {"query": query})
    assert not result.ok
    assert result.error_type in {
        ToolErrorType.NOT_ALLOWED,
        ToolErrorType.INVALID_ARGS,
    }


def test_sql_select_is_read_only_and_capped_at_50_rows():
    result = execute_tool("sql_query", {"query": "SELECT * FROM orders"})
    assert result.ok
    data = json.loads(result.content)
    assert 0 < len(data["rows"]) <= 50
    assert result.truncated


def test_sql_zero_rows_is_success_with_zero_rows_content():
    result = execute_tool(
        "sql_query", {"query": "SELECT * FROM employees WHERE employee_id < 0"}
    )
    assert result.ok
    assert result.content == "0 rows"


def test_sql_long_query_is_cut_off_near_two_seconds():
    started = time.monotonic()
    result = execute_tool(
        "sql_query",
        {
            "query": (
                "SELECT sum((a.order_id%97)*(b.order_id%89)*"
                "(c.order_id%83)*(d.order_id%79)*1.0) "
                "FROM orders a, orders b, orders c, orders d"
            )
        },
    )
    assert not result.ok
    assert result.error_type is ToolErrorType.TIMEOUT
    assert time.monotonic() - started < 2.5


def test_sql_missing_database_is_typed_internal_failure(monkeypatch, tmp_path):
    monkeypatch.setattr("tools.sql_query.SEED_DB", tmp_path / "missing.sqlite")
    result = execute_tool("sql_query", {"query": "SELECT 1"})
    assert not result.ok
    assert result.error_type is ToolErrorType.INTERNAL


def test_kb_search_returns_top_three_and_empty_is_typed():
    relevant = execute_tool("kb_search", {"query": "return policy days"})
    assert relevant.ok
    assert "returns-policy" in relevant.content
    assert relevant.content.count("[doc:") <= 3

    empty = execute_tool("kb_search", {"query": "volcanic alien spacecraft"})
    assert not empty.ok
    assert empty.error_type is ToolErrorType.EMPTY_RESULT


def test_web_search_disabled_in_tests_without_importing_network_client(monkeypatch):
    from tools.tool_registry import get_tool_schemas

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "true")
    result = execute_tool("web_search", {"query": "offline"})
    assert not result.ok
    assert result.error_type is ToolErrorType.NOT_ALLOWED
    assert "web_search" not in {s["function"]["name"] for s in get_tool_schemas()}


def test_web_search_requires_explicit_enable_flag(monkeypatch):
    from tools.tool_registry import get_tool_schemas

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "false")
    assert "web_search" not in {
        schema["function"]["name"] for schema in get_tool_schemas()
    }


def test_tool_schemas_include_limits_and_liveness_metadata(monkeypatch):
    from tools.tool_registry import get_tool_schemas, get_tool_specs

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "true")
    specs = get_tool_specs(app_env="development")
    assert all(spec.max_args_chars > 0 and spec.timeout_s > 0 for spec in specs)
    assert any(spec.live for spec in specs)
    assert "web_search" in {schema["function"]["name"] for schema in get_tool_schemas()}


def test_registry_rejects_unexpected_argument_fields():
    result = execute_tool("calculator", {"expression": "2+2", "unexpected": "value"})
    assert not result.ok
    assert result.error_type is ToolErrorType.INVALID_ARGS


def test_seed_database_is_read_only():
    from tools.sql_query import SEED_DB

    with closing(
        sqlite3.connect(f"file:{SEED_DB.as_posix()}?mode=ro", uri=True)
    ) as connection:
        with pytest.raises(sqlite3.OperationalError):
            connection.execute("INSERT INTO employees DEFAULT VALUES")


def test_seed_fixture_generator_is_deterministic_and_bounded(tmp_path):
    from evals.fixtures.make_seed import build_seed

    database = tmp_path / "seed.sqlite"
    build_seed(output_path=database)
    first_hash = hashlib.sha256(database.read_bytes()).hexdigest()
    build_seed(output_path=database)
    second_hash = hashlib.sha256(database.read_bytes()).hexdigest()
    with closing(sqlite3.connect(database)) as db:
        row_count = sum(
            db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("employees", "products", "orders", "order_items")
        )
    assert first_hash == second_hash
    assert 200 <= row_count <= 500
    assert database.stat().st_size < 1_000_000

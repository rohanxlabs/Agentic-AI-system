"""Read-only SQLite query tool over the deterministic M4 seed database."""

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from tools.result import TOOL_RESULT_MAX_CHARS, ToolErrorType, ToolResult

SEED_DB = Path(__file__).resolve().parents[1] / "evals" / "fixtures" / "seed.sqlite"
MAX_ROWS = 50
QUERY_TIMEOUT_SECONDS = 2.0
MAX_QUERY_CHARS = 4000
_ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
}


def query_database(query: Any) -> ToolResult:
    """Execute exactly one SELECT against the fixture DB in read-only mode."""
    started = time.monotonic()
    if not isinstance(query, str) or not query.strip():
        return _error(
            ToolErrorType.INVALID_ARGS, "query must be a non-empty string", started
        )
    if len(query) > MAX_QUERY_CHARS:
        return _error(ToolErrorType.INVALID_ARGS, "query is too long", started)
    if not SEED_DB.is_file():
        return _error(ToolErrorType.INTERNAL, "seed database is unavailable", started)

    deadline = started + QUERY_TIMEOUT_SECONDS
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(
            f"file:{SEED_DB.as_posix()}?mode=ro", uri=True, timeout=0.1
        )
        connection.execute("PRAGMA query_only=ON")
        connection.set_authorizer(_authorize)
        connection.set_progress_handler(
            lambda: 1 if time.monotonic() >= deadline else 0, 1000
        )
        cursor = connection.execute(query)
        columns = [column[0] for column in cursor.description or []]
        rows = cursor.fetchmany(MAX_ROWS + 1)
        truncated = len(rows) > MAX_ROWS
        rows = rows[:MAX_ROWS]
        if not rows:
            return ToolResult(
                ok=True,
                content="0 rows",
                latency_ms=(time.monotonic() - started) * 1000,
            )
        data = [
            {columns[index]: _json_value(value) for index, value in enumerate(row)}
            for row in rows
        ]
        content = json.dumps({"columns": columns, "rows": data}, ensure_ascii=False)
        while data and len(content) > TOOL_RESULT_MAX_CHARS:
            data.pop()
            truncated = True
            content = json.dumps({"columns": columns, "rows": data}, ensure_ascii=False)
        return ToolResult(
            ok=True,
            content=content,
            truncated=truncated,
            latency_ms=(time.monotonic() - started) * 1000,
        )
    except sqlite3.DatabaseError as exc:
        if "interrupted" in str(exc).lower() and time.monotonic() >= deadline:
            return _error(
                ToolErrorType.TIMEOUT, "query exceeded 2 second limit", started
            )
        if isinstance(exc, sqlite3.ProgrammingError) and "one statement" in str(exc):
            kind = ToolErrorType.INVALID_ARGS
        elif "not authorized" in str(exc).lower():
            kind = ToolErrorType.NOT_ALLOWED
        else:
            kind = ToolErrorType.INVALID_ARGS
        return _error(kind, str(exc), started)
    except Exception:
        return _error(ToolErrorType.INTERNAL, "query failed internally", started)
    finally:
        if connection is not None:
            connection.close()


def _authorize(
    action: int, _arg1: str | None, _arg2: str | None, _db: str | None, _src: str | None
) -> int:
    return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


def _json_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _error(kind: ToolErrorType, message: str, started: float) -> ToolResult:
    return ToolResult(
        ok=False,
        error_type=kind,
        error_message=message[:500],
        latency_ms=(time.monotonic() - started) * 1000,
    )

"""Demo-only DuckDuckGo search using the maintained ``ddgs`` package."""

import logging
import re
import time
from typing import Any

from tools.result import ToolErrorType, ToolResult

logger = logging.getLogger(__name__)
MAX_QUERY_LEN = 200
MAX_SNIPPET_LEN = 200
MAX_TITLE_LEN = 120


def search(query: Any, max_results: int = 3) -> ToolResult:
    """Search the live web; the registry disables this in tests and evals."""
    started = time.monotonic()
    if not isinstance(query, str) or not query.strip():
        return _error(
            ToolErrorType.INVALID_ARGS, "query must be a non-empty string", started
        )
    query = query.strip()[:MAX_QUERY_LEN]
    try:
        from ddgs import DDGS

        raw_results = DDGS().text(query, max_results=min(max(max_results, 1), 5))
    except Exception:
        logger.warning("Demo web search failed", exc_info=True)
        return _error(ToolErrorType.UPSTREAM, "search provider unavailable", started)
    if not raw_results:
        return _error(ToolErrorType.EMPTY_RESULT, "no web results found", started)
    formatted: list[str] = []
    for index, result in enumerate(raw_results, 1):
        title = _sanitise(result.get("title", ""), MAX_TITLE_LEN)
        body = _sanitise(result.get("body", ""), MAX_SNIPPET_LEN)
        url = _sanitise_url(result.get("href", ""))
        text = f"{index}. {title}"
        if body:
            text += f"\n   {body}"
        if url:
            text += f"\n   {url}"
        formatted.append(text)
    content = "\n\n".join(formatted)
    return ToolResult(
        ok=True, content=content, latency_ms=(time.monotonic() - started) * 1000
    )


def _sanitise(text: Any, max_len: int) -> str:
    if not isinstance(text, str):
        return ""
    text = re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]", "", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 3] + "..."
    return text


def _sanitise_url(url: Any) -> str:
    if not isinstance(url, str):
        return ""
    url = url.strip()
    return url[:300] if url.startswith(("http://", "https://")) else ""


def _error(kind: ToolErrorType, message: str, started: float) -> ToolResult:
    return ToolResult(
        ok=False,
        error_type=kind,
        error_message=message,
        latency_ms=(time.monotonic() - started) * 1000,
    )

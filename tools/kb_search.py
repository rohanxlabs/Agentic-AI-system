"""Deterministic BM25 search across the committed KB fixture documents."""

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

from tools.result import ToolErrorType, ToolResult

KB_DIR = Path(__file__).resolve().parents[1] / "evals" / "fixtures" / "kb"
MAX_QUERY_CHARS = 500
MAX_SNIPPET_CHARS = 600
TOP_K = 3


@dataclass(frozen=True)
class _Document:
    identifier: str
    text: str
    tokens: list[str]


def search_kb(query: Any) -> ToolResult:
    started = time.monotonic()
    if not isinstance(query, str) or not query.strip():
        return _error(
            ToolErrorType.INVALID_ARGS, "query must be a non-empty string", started
        )
    if len(query) > MAX_QUERY_CHARS:
        return _error(ToolErrorType.INVALID_ARGS, "query is too long", started)
    docs = _load_documents()
    if not docs:
        return _error(ToolErrorType.EMPTY_RESULT, "knowledge base is empty", started)
    tokenized = [doc.tokens for doc in docs]
    ranker = BM25Okapi(tokenized)
    scores = ranker.get_scores(_tokens(query))
    selected = sorted(enumerate(scores), key=lambda item: (-float(item[1]), item[0]))
    hits = [docs[index] for index, score in selected if score > 0][:TOP_K]
    if not hits:
        return _error(
            ToolErrorType.EMPTY_RESULT, "no relevant knowledge-base results", started
        )
    content = "\n\n".join(
        f"[doc:{doc.identifier}] {doc.text[:MAX_SNIPPET_CHARS]}" for doc in hits
    )
    return ToolResult(
        ok=True, content=content, latency_ms=(time.monotonic() - started) * 1000
    )


def _load_documents() -> list[_Document]:
    docs: list[_Document] = []
    if not KB_DIR.is_dir():
        return docs
    for path in sorted(KB_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8").strip()
        tokens = _tokens(text)
        if tokens:
            docs.append(_Document(path.stem, text, tokens))
    return docs


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _error(kind: ToolErrorType, message: str, started: float) -> ToolResult:
    return ToolResult(
        ok=False,
        error_type=kind,
        error_message=message,
        latency_ms=(time.monotonic() - started) * 1000,
    )

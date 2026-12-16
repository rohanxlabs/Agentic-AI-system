# M4 report — Tools and reliability layer

## Changed

- Migrated all registered tools and dispatch to `ToolResult`, including typed failures, content caps, attempts, and rate-limit retry hints.
- Hardened the AST calculator against invalid input, oversized expressions, exponent growth, division by zero, and non-finite values.
- Added a read-only SQLite `sql_query` tool, deterministic seed generator, 430-row fixture database, and ten short KB documents.
- Added deterministic top-three BM25 KB search and a demo-only `ddgs` web search tool. The registry exposes only enabled schemas; web search requires an explicit flag and is disabled in test/eval/CI.
- Added switchable retries, full-jitter backoff, circuit breaking, identical-call detection, and the shared run budget guard. Moved B6 regressions to passing tests.
- Recorded the owner-approved `ToolResult.retry_after_s` contract update in standalone commit `476a295`.

## Verification

- `ruff check .`: passed.
- `ruff format --check .`: passed (60 files formatted).
- mypy on present targets (`agents tools llm reliability evals`): passed (26 source files).
- `pytest -q`: 202 passed, 6 xfailed. The remaining expected failures cover B5, B7, and B8 work scheduled for M5.
- The SQL timeout and calculator bounds were tested locally. Tests use deterministic fixtures/stubs and do not call the live web or an LLM provider.

## Left

- B5, B7, and B8 are scheduled for M5. Observability and tool-call spans are M6 scope.
- `web_search` is demo-only; its live path was not exercised. It is disabled unless `WEB_SEARCH_ENABLED=true` and is always omitted in test/eval/CI.
- The renamed DuckDuckGo package is used through `ddgs`; the old PyPI project page states that the package was renamed.

## Risks and unsure

- The mechanisms handle typed failures and repeated calls, but they do not detect a well-formed wrong answer. M8 fault injection is intended to measure that residual risk.
- The raw AGENTS.md mypy command names `observability/`, which does not exist at M4. The repository check script only includes target directories that exist.

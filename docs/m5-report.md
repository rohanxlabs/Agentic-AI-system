# M5 report

## Changed

- `/run` returns `RunResult`; streaming returns SSE v2 events and the session capability in `X-Session-ID`.
- Runs are serialized per session. A second active run receives HTTP 409, and cancelling the stream cancels the manager iterator.
- Added bounded in-process run lookup and trace routes, `/ready`, generic error responses with `error_id`, and HTTP-status-based metrics. Removed `/agents/status`.
- Session IDs are validated before lookup or file access, resolved memory paths stay within the session directory, and deleting a session deletes its LTM file.
- LTM has an enable switch, similarity threshold, FIFO cap, atomic replacement persistence, and TTL cleanup at startup and periodically.
- Auth compares API keys with `hmac.compare_digest`; forwarded IPs are used only with `TRUST_PROXY=true`. Production startup rejects empty or placeholder keys. Reload is controlled by `UVICORN_RELOAD` and defaults off outside development.
- Added the single-tenant/session-capability note and M5 request sequence in `docs/architecture.md`.

## Left for later milestones

- Trace spans and persisted traces remain M6 work; the M5 trace route returns the known trace ID with an empty span list.
- The frontend still has its public API-key configuration; the server-side proxy and removal are M9 work.
- `observability/` does not exist until M6, so the exact AGENTS mypy command cannot run yet. Mypy passed for the current directories: `agents tools llm reliability evals`.

## Checks

- `ruff check .` — passed.
- `ruff format --check .` — passed.
- `mypy agents tools llm reliability evals` — passed (26 source files).
- `pytest -q` — passed (216 tests).

## Risks and uncertainty

- Run results are kept in a bounded in-process cache, so a restart or a request routed to another worker will not find them. Durable trace storage is scheduled for M6.
- The memory embedder loads lazily and may require the configured model to be available when LTM is first used; tests inject a deterministic embedder.

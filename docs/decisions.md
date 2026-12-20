# Decisions

## M0 — Development tools

- **Ruff:** Added for linting and formatting, as required by `SPEC.md` §7.
- **mypy:** Added for the static type check required by `SPEC.md` §7.
- **Ruff rules:** Enable `B` and `ASYNC`; remove global `E402`/`F401` suppression. Keep observed per-file exceptions for M3/M5 legacy rewrites and startup dependency availability probes. Retain `E402` for regression conftest because its imports follow root-path bootstrap. Remove unused imports from maintainable files. M3 removed ad-hoc verification scripts after converting their useful checks to tests.

## M2 — Default model

- **Model:** Use `llama-3.1-8b-instant` for all roles, as selected by the owner. Keep the model configurable. Small-model tool-calling flakiness is deliberate; the reliability work should measure how the system handles it.
- **Tool call ID:** Add `id: str` to `ToolCallRequest`. The owner approved this §5.6 contract clarification because the provider ID must be returned with a tool result in the following LLM request.

## M2.1 — Timeout budget

- A timeout is one total logical-call budget including retries and retry sleeps. At each attempt, the remaining time is divided by the attempts left; the first attempt of three therefore gets one third of the initial budget. A hanging-first-attempt regression test verifies the retry succeeds within that allocation.

## M4 — Tool dependencies

- **DuckDuckGo client:** Replace the old `duckduckgo-search` distribution with `ddgs`; [PyPI marks the old project as renamed](https://pypi.org/project/duckduckgo-search/). Use the new `ddgs.DDGS` import for the demo-only live-search tool.
- **KB ranking:** Add `rank-bm25` for the SPEC-required deterministic BM25 retrieval over the local KB fixture. No embedding model or vector store is introduced.
- **Tool retry hint:** Add the owner-approved optional `ToolResult.retry_after_s` field so a rate-limited tool can communicate its retry delay. It is valid only with `RATE_LIMITED` and a non-negative value; a hint beyond remaining wall time prevents retry.

## M6 — Observability dependencies

- **OpenTelemetry API and SDK:** Add `opentelemetry-api` and `opentelemetry-sdk` for the SPEC §6.8 span model and custom JSONL span exporter. No collector or exporter service is required. The owner approved these dependencies for M6; the compatible-release pins are aligned at `~=1.46.1`.
- **OTLP exporter:** Add `opentelemetry-exporter-otlp` so deployments can opt into OTLP export when `OTEL_EXPORTER_OTLP_ENDPOINT` is configured, as allowed by SPEC §6.8. Local JSONL remains the default; the owner approved this optional exporter for M6.

## M9 — Proxy forwarding policy

- **Trusted client IP forwarding:** The Next.js server proxy overwrites `X-Forwarded-For` with the platform-supplied `x-real-ip`; the backend uses its last entry only when `TRUST_PROXY=true`. Enable that setting only behind a trusted proxy that overwrites client-supplied forwarding headers.

## M7 — Unanswerable grading

- **Allowed numerical references in abstentions:** The unanswerable grader requires the task goal. It rejects new digits and number-word quantities unless the quantity is in the goal or a local KB document. KB quantities match by number and unit, so a cited “5 business days” does not authorize “5 years”; a “one-year” KB fact does authorize “1 year.” Number words without a listed unit do not count, which leaves idioms such as “no one” valid.

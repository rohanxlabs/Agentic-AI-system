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

# Decisions

## M0 — Development tools

- **Ruff:** Added for linting and formatting, as required by `SPEC.md` §7.
- **mypy:** Added for the static type check required by `SPEC.md` §7.
- **Ruff rules:** Enable `B` and `ASYNC`; remove global `E402`/`F401` suppression. Keep only observed legacy per-file exceptions until M3/M5 rewrites; retain `E402` for regression conftest because its imports follow root-path bootstrap. Remove unused imports from maintainable files.

## M2 — Default model

- **Model:** Use `llama-3.1-8b-instant` for all roles, as selected by the owner. Keep the model configurable. Small-model tool-calling flakiness is deliberate; the reliability work should measure how the system handles it.
- **Tool call ID:** Add `id: str` to `ToolCallRequest`. The owner approved this §5.6 contract clarification because the provider ID must be returned with a tool result in the following LLM request.

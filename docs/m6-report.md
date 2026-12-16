# M6 report

## Changed

- Added per-run OpenTelemetry providers with `run`, `step`, `llm_call`, and `tool_call` spans.
- LLM spans record model, input/output tokens, latency, and status. Tool spans record name, status, error type, latency, and attempts. Prompts and exception text are not recorded as span attributes.
- Added a batched local `SpanExporter` that writes one JSONL file per trace at `logs/traces/<trace_id>.jsonl`. It is ignored by git. When `OTEL_EXPORTER_OTLP_ENDPOINT` is set, the approved gRPC OTLP exporter is added as an optional second processor.
- Run usage is reconstructed from exported spans, including tokens, LLM calls, tool attempts, wall time, and cost when prices are configured.
- `/runs/{id}/trace` returns the exported spans and a nested tree. Added `config/pricing.json` with null input/output rates for the selected model, plus a README note.
- Added the owner-approved OpenTelemetry API, SDK, and OTLP exporter direct dependencies; reasons are recorded in `docs/decisions.md`.

## Left for later milestones

- Owner-supplied model prices remain unset. `cost_usd` is therefore `null`.
- OTLP export configuration is covered without contacting a collector; no live collector was available or required for this milestone.
- Frontend trace visualization remains M9 work.

## Checks

- `ruff check .` — passed.
- `ruff format --check .` — passed.
- `mypy agents tools llm reliability observability evals` — passed (28 source files).
- `pytest -q` — passed (219 tests).

## Risks and uncertainty

- The run trace is exported when the run finishes; a client querying the trace while a stream is still active may see a partial file.
- OTLP endpoint connectivity and collector compatibility were not tested against a live service. Local JSONL export is the default and works without one.

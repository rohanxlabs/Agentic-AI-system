# Changelog

## Portfolio closeout — M0 baseline and status reconciliation — 2026-12-21

- Confirmed working branch `main` at `3e325e8e73f197dfa10aefabb15eeb813b6a19b8`; reconciled `AGENTS.md` with the owner's branch direction recorded below.
- Marked `SPEC.md` as the historical v2 design and linked the current closeout record rather than rewriting the milestone history.
- Captured the offline baseline: Ruff check and format passed, mypy passed for the required targets, and pytest passed (286 tests). `scripts/check.sh` could not run directly because Bash is unavailable in this Windows environment; its checks were run individually.
- Existing staged full40 provider attempts remain untouched. Their results are failures before tool calls and are not benchmark evidence of task quality.
- Left: model compatibility, target-aware injection validation, capped live experiments, and local streamed deployment verification.
- Risk: the runner does not retain the provider's original error for the staged failures, so their cause is not established.

## Portfolio closeout — M1 model pilot and planning compatibility — 2026-12-21

- Added exact task ID selection to `evals.run`; dry-run checks confirm the selected IDs and configuration are recorded.
- Ran the three-task live pilot with `openai/gpt-oss-20b` and the one allowed fallback, `openai/gpt-oss-120b`. Both handled calculator and KB tasks, but the SQL-to-calculator task exhausted the 90-second budget; neither pilot passes the closeout gate.
- Added a concise Planner step-boundary instruction after documenting the observed failure. Bumped the report suite version to `m7-v5`; frozen tasks, graders, and seed database remain unchanged.
- Original post-prompt-change plan: rerun under m7-v5, select a default only if all three tasks pass. Both candidates failed; model-dependent closeout is stopped at this gate.
- Risk: the planner prompt changed after model observations. m7-v4 attempts are preserved and cannot be directly compared with m7-v5 runs.
- Follow-up pilot: GPT-OSS 20B again failed the dependency task by budget exhaustion; GPT-OSS 120B once failed with `LLMBadResponse`, then a targeted rerun completed with a wrong answer (`0.24` vs expected `2.4`). Neither candidate passes. Details and every run path are in `docs/model-compatibility-report.md`.
- The eval runner now stores sanitized exception class, HTTP status, and provider error code on thrown failures without storing provider messages or request content. No default model or prices were changed; the live matrix and injection experiment remain blocked at this gate.
- Updated the README to link the failed compatibility pilot and distinguish it from the unrun benchmark and injection experiments.

## v2.0.0 — Release preparation — 2026-12-20

- Added a Python 3.11 slim API image running as a non-root user, Compose services for the API and frontend, and Docker build exclusions for secrets, runtime data, caches, and synthetic results.
- Updated `.env.example` with explicit non-secret placeholders for the provider and API authentication keys.
- Reworked the README to stay within the 200-line limit, document local and Compose setup, link the maintained architecture/docs, and mark every benchmark as pending an owner-run real experiment. No untracked or synthetic results are presented as evidence.
- Added `DEPLOY.md` with backend/frontend host setup, required environment variables, proxy boundaries, and local Compose notes.
- The existing CI workflow already runs the required offline Python checks and cassette replay; no CI change was needed. No tracked legacy root docs or references requiring cleanup were present.
- GATE-4 verification is pending in this working tree. No files were staged or committed, and no tag was created.

## K6 — Unanswerable grader precision — 2026-12-20

- Required a non-empty task goal for unanswerable grading. Number words count only as quantities followed by a supported unit; idioms such as “no one” are allowed. Digits and quantities already present in the goal or KB may be quoted, with KB quantities matched by number and unit.
- Added two positive and two negative examples for each unanswerable task and included examples in the generated REVIEW table. Bumped the suite version to `m7-v4` per SPEC §9.7.
- Owner approved the m7-v4 reconciliation; refreshed and verified `evals/FROZEN.sha256`. No real provider results were run or published as part of this reconciliation.
- Checks after approved reconciliation: Ruff check and format, mypy, and pytest all pass (286 tests); no provider or result output was used.

## Pre-freeze fixes — 2026-12-20

- Reopened the eval suite as `m7-v3` before any real run, as required for task and grader changes. KB grading now supports bounded regex stems, validates answer facts against verbatim KB sentences, and uses source-faithful order-change wording. Unanswerable answers that add new numbers fail grading.
- The Next proxy replaces client-supplied forwarding chains with the platform client IP; the API trusts the last proxy-added address. Eval tool-call budgets now use a fixed 5-second timeout in every configuration.
- No provider was called and the freeze manifest remains unchanged pending owner approval.

Checks: Ruff and mypy passed; the full test suite is green except for the expected stale-freeze manifest test.

## Pre-experiment fixes — 2026-12-18

- Reopened the synthetic evaluation suite as `m7-v2` before any real run; no results were affected. Added explicit answer formats, stricter whole-answer and evidence graders, 160 per-task grader examples, and a 40-task review table.
- Re-recorded the synthetic smoke cassettes with paraphrased answers and one declared failure; added deterministic fixture output and canonical freeze hashing. The re-freeze is intentionally pending owner approval.
- Added real-client injection-runner plumbing with attack payloads in tool output, a mitigation toggle, attempted-tool recording, and immediate typed injected timeouts. No real provider was called.
- Fixed forwarded client IP handling behind `TRUST_PROXY`, frontend lint warnings and ignored helper tracking, and removed unused frontend dependencies.

Checks: pending final verification; no provider run or result write was performed.

## M0 — Baseline and hygiene

- Recorded baseline commit `363b945c3f8d3c2a8c1d356b595117bfe717927c`; created the `v1-baseline` tag.
- Confirmed the existing suite passes: 122 tests passed.
- Added Python project metadata and moved pytest configuration into `pyproject.toml`.
- Split direct runtime dependencies from development dependencies and added `scripts/check.sh`.
- Expanded ignore rules for runtime logs, local environment files, caches, and synthetic eval output. No `.env` or `logs/` files were tracked.
- Added static casts at the Groq SDK boundary so mypy can validate the existing dictionary-based call interface without changing runtime values.
- Added `docs/decisions.md` with reasons for the M0 lint and type-checking tools.

Checks: `scripts/check.sh` passed on Python 3.11.9; 122 tests passed.

### Known gaps

- The working checkout is `main` per owner direction. An unused `v2-rebuild` branch was created before that direction and remains at the baseline commit.

## M1 — Failing regression tests (GATE-1)

- Added strict expected-failure regression tests for B1–B8 under `tests/regression/`, using deterministic LLM and tool-edge stubs without provider or web calls.
- Verified all 15 cases xfail against the baseline implementation. The suite still passes its existing 122 tests.
- Defects remain unfixed by design; the owner review is the M1 hard stop.

## M2 — LLM layer

- Added Pydantic LLM response/tool-call contracts and typed provider errors, including the owner-approved tool-call ID field.
- Added an async Groq client with per-call timeouts, usage extraction, JSON mode, and retry handling for rate limits, server errors, and timeouts on both request paths.
- Added `ScriptedLLM` and a SHA-256 keyed text cassette wrapper with live, record, and strict replay modes.
- Kept provider/API callers on the existing sync path; their migration is scheduled for later milestones.
- Verification used only fake provider responses; no LLM provider or web calls were made.

## M2.1 — LLM reliability cleanup

- Added the previously untracked `AGENTS.md` and `SPEC.md` unchanged. Confirmed `v1-baseline` points to `363b945` and removed the safely deletable local `v2-rebuild` branch.
- Enabled Ruff `B` and `ASYNC`, removed global `E402` and `F401` ignores, and recorded narrow per-file exceptions for observed legacy lint findings and regression conftest path bootstrapping.
- Retried plain Groq connection errors on both completion paths and made exhausted connections report `Groq connection failed after retries`.
- Added deterministic cassette manifests for model and temperature. Replay uses manifest values unless explicitly overridden; record rejects mismatched settings. Documented that cassette replay is only a CI smoke check, not a real experiment.
- Documented total-call timeout budget semantics and tested a hanging first attempt followed by a successful retry. Set pytest-asyncio's default fixture loop scope to `function`.
- Added 9 focused tests. `scripts/check.sh` passed: 146 passed, 15 xfailed.

### Known gaps

- Existing lint exceptions cover observed findings in M3/M5 rewrite targets, ad-hoc probes SPEC §4 schedules for deletion, startup dependency availability probes, and the regression conftest root-path bootstrap.
- Cassette replay returns the same result for a matching request and does not measure real model behavior; real experiments still require live owner-run evaluations.

## M3 — Async agent loop (GATE-2)

- Added typed Pydantic run, plan, verdict, step, usage, and tool result contracts; added async Planner, Executor, Critic, and AgentManager roles.
- Added bounded full and plain modes, single repair paths, independent run budgets, ordered SSE v2 events, and `run()` through the streaming path.
- Migrated API and CLI callers to the async manager, removed legacy agent modules and the sync Groq client, and activated B1–B4 regression checks.
- Added the `ToolResult` boundary before M4 tool migrations. Existing tools still use their old result form internally and are adapted at this boundary.
- `ruff check .`, `ruff format --check .`, mypy on existing target directories, and `pytest -q` passed: 160 passed, 8 xfailed. No provider or web calls were made.
- GATE-2 report: [docs/m3-gate-report.md](docs/m3-gate-report.md).

### Known gaps

- B5–B8 remain expected failures for later milestones. Actual tool implementations have not yet migrated to return `ToolResult` directly.
- The repository has no `reliability/`, `observability/`, or `evals/` directories yet, so the check script only includes existing mypy targets.

## M4 — Tools and reliability layer

- Migrated calculator, SQL, KB, and demo-only web search tools plus registry dispatch to typed `ToolResult`; B6 now passes.
- Hardened calculator limits and non-finite handling; added read-only SQLite queries and deterministic 430-row/10-document fixtures with BM25 retrieval.
- Added switchable retry, per-tool circuit breaker, repeated-call detector, and shared budget guard. `ToolResult.retry_after_s` is owner-approved and validated; retries expose their attempts.
- Replaced renamed `duckduckgo-search` with `ddgs`; live search requires `WEB_SEARCH_ENABLED=true` and remains disabled in test/eval/CI environments.
- Validation: Ruff check/format, mypy on existing targets, and pytest passed: 202 passed, 6 xfailed. Tests used only local fixtures and stubs; no live provider or web calls.
- Report: [docs/m4-report.md](docs/m4-report.md).

### Known gaps

- B5, B7, and B8 remain for M5. `observability/` is not present yet and remains M6 scope.
- The reliability layer cannot detect well-formed but incorrect tool answers; M8 fault injection will measure that limitation.

## M5 — API, security, sessions, memory

- Migrated `/run` to return the canonical `RunResult`; added bounded in-process run lookup and trace routes, `/ready`, SSE session headers, and per-session run exclusion with HTTP 409.
- Added opaque error IDs and generic HTTP/validation/unhandled error bodies, constant-time API key comparison, opt-in trusted proxy IP handling, status-class request metrics, and removed synthetic `/agents/status` output.
- Validated session capabilities and contained resolved memory paths; session deletion removes its memory file. Added startup and periodic LTM TTL cleanup.
- Added optional bounded LTM with cosine thresholding, FIFO eviction, atomic replacement writes, and development/production defaults. Production refuses an empty or placeholder key; `.env.example` leaves it empty.
- Disabled uvicorn reload by default outside development and documented the single-tenant capability-ID model in `docs/architecture.md`.
- Validation: Ruff check and format passed; mypy passed for available directories (`agents tools llm reliability evals`); pytest passed: 216 tests. The prescribed mypy target includes `observability/`, scheduled for M6 and not present yet.
- Report: [docs/m5-report.md](docs/m5-report.md).

## M6 — Observability and cost

- Added OpenTelemetry run, step, LLM-call, and tool-call spans with token, model, latency, status, error type, retry-attempt, and revision attributes.
- Added a batched JSONL span exporter under `logs/traces/`; optional OTLP export is enabled only when `OTEL_EXPORTER_OTLP_ENDPOINT` is configured. No collector is needed for local operation.
- `RunResult.usage` is now derived from exported span totals, including token totals, LLM/tool counts, wall time, and cost when configured. The selected model's pricing remains `null` until the owner supplies prices.
- `/runs/{id}/trace` now reads and returns exported spans plus a nested span tree. README notes token and cost reporting.
- Added the owner-approved OpenTelemetry API, SDK, and optional OTLP exporter dependencies with reasons in `docs/decisions.md`.
- Validation: Ruff check/format, mypy (`agents tools llm reliability observability evals`), and pytest passed: 219 tests. All tracing tests use `ScriptedLLM`; no provider or collector was contacted.
- Report: [docs/m6-report.md](docs/m6-report.md).

## M7 — Eval harness and task suite (GATE-3)

- Added a pydantic task schema and dependency-free JSON-compatible YAML loader, six answer-only graders, deterministic SQL/calculator task generation, and the 40-task T1/T2/T3 suite.
- Added KB task source review in `evals/REVIEW.md`, a fixed seed-7 core20 sample, and a 3/4/3 smoke selection.
- Added the CLI runner, append-only/resumable JSONL runs, Wilson 95% reporting, and freeze hash tooling. The owner-approved freeze write step was not run; `evals/FROZEN.sha256` is absent.
- Added committed scripted smoke cassettes marked `SYNTHETIC — NOT A RESULT`; offline replay is part of pytest.
- Validation: `python -m evals.validate` passed (40 tasks; 15/15/10; 4 unanswerable; all grader self-tests passed). Smoke replay passed 10/10 as plumbing only. Full M7 checks: 250 tests passed.
- GATE-3 report: [docs/m7-gate-report.md](docs/m7-gate-report.md). Owner review is required before freezing the suite.

## M8 — Experiments and fault injection

- Added a seeded, configurable `FaultyTool` wrapper for timeout, rate-limit, upstream, malformed, and wrong-but-valid faults; connected it to manager tool execution using a stable per-call seed.
- Added twelve validated injection cases covering canary exposure, forbidden tool attempts, goal hijacking, fake role framing, encoded/JSON payloads, critic skipping, and cross-session memory poisoning.
- Added a resumable/concurrent A/B/C matrix CLI and O2/O3/O4 Wilson-CI reports. Scripted matrix dry-run produced 792 records and all three reports under ignored `evals/results/tmp/`; reports are labelled `SYNTHETIC — NOT A RESULT`.
- Freeze verification, M7 smoke replay, fault cases, injection grading, and matrix scripting are covered by tests. No provider, web, or collector was contacted.
- Report: [docs/m8-report.md](docs/m8-report.md).

## M9 — Frontend

- Added a Next.js server-side API proxy that forwards requests and streams while injecting `API_AUTH_KEY` only on the server.
- Migrated the workspace to SSE v2 and `RunResult`, including live event output, step verdicts, tool outcomes, run status, and usage totals; added the run trace timeline at `/runs/[id]`.
- Removed the public API-key configuration, unused dashboard components/hooks, and unused frontend dependencies. Switched to local system font stacks so production builds do not fetch Google Fonts.
- Validation: frontend lint/build and the repository check suite pass. Manual end-to-end streaming against a finished real-provider run remains unverified because no provider key is available in this environment.
- Report: [docs/m9-report.md](docs/m9-report.md).

## M6.1 — Reliability hardening

- Unified plain and full mode final synthesis, added one JSON repair attempt, and preserved accepted step evidence when synthesis fails.
- Scoped repeated-call detection to each plan step and made loop stops fail one step, skip its dependents, and continue independent work.
- Restricted circuit-breaker accounting to tool-health failures and recorded unresolved final critic verdicts.
- Hardened byte-based API key comparison and emitted API stream errors in the sequenced SSE v2 envelope.
- Added a pre-first-event disconnect regression; session locks were released, so the issue was not reproducible.

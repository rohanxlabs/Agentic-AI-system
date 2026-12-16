# Changelog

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

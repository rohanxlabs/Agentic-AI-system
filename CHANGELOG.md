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

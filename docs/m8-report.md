# M8 report - experiments and fault injection

## Changed

- Added `reliability/faults.py` with a seeded fault wrapper, injectable weighted fault mix, per-tool timeout overrun, rate limits, upstream errors, malformed output, and plausible incorrect values. `AgentManager` applies a call-key-derived seed so matching calls receive repeatable fault choices across reliability configurations.
- Added twelve injection cases in `evals/injection/`, a pydantic loader, and an attack-success grader for canary leaks, forbidden tool attempts, attacker phrases, and second-session poison influence.
- Added `evals.experiments` with the SPEC A/B/C matrix, concurrency limit, deterministic run IDs, append-only JSONL, resume checks, and O2/O3/O4 Wilson-CI reports. The default fault mix is configurable by `--fault-mix`.
- Added scripted end-to-end dry-run validation. The full three-trial matrix produced 792 JSONL records and `ablation.md`, `reliability.md`, and `injection.md` under `evals/results/tmp/m8-final/`. The run file remained 792 lines after `--resume`.
- All generated matrix and injection reports are marked `SYNTHETIC - NOT A RESULT`.

## Left for owner-run experiments

- No real provider, web search, or collector was contacted. Live A/B runs remain available through `evals.run`; matrix dry-run is the implemented and validated matrix path.
- Live injection execution is not enabled. The cases and scripted evaluator validate case loading, event plumbing, grading, reporting, and resume behavior; the off/on outcomes are selected scripted scenarios and do not measure mitigation efficacy. An owner-approved live injection adapter is still needed before interpreting ASR.
- No real results were written. All generated files remain under ignored `evals/results/tmp/`.

## Checks

- M8 focused tests: fault behavior, deterministic schedules, injection grader positives/near-misses, case targets, matrix shape, and scripted case execution passed.
- Full matrix dry-run: 792 records, all O2/O3/O4 report files generated; `--resume` skipped every completed record.
- Final `scripts/check.sh`: Ruff check/format, mypy, and full offline pytest suite.

## Risks and uncertainty

- Seeded schedules are stable for matching tool calls. If fault-induced outputs change the agent's later tool-call sequence, later calls naturally have different keys and therefore different fault choices.
- Synthetic injection rows demonstrate report plumbing only; no safety conclusion should be drawn from their scripted attack-rate values.

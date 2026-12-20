# Portfolio closeout status

Status recorded 2026-12-21, from commit `3e325e8e73f197dfa10aefabb15eeb813b6a19b8` on `main`.

## Baseline

- Ruff lint and format checks pass.
- Mypy passes for `agents tools llm reliability observability evals`.
- Pytest passes: 286 tests.
- GitHub Actions for the baseline commit passed both Python and frontend jobs.
- The shell script `scripts/check.sh` could not be invoked directly in this Windows environment because Bash is unavailable. Its Python checks were run individually.

The local Python 3.11 environment was missing project dependencies. The declared runtime and development dependencies needed by the checks were installed in the ignored `.venv`; the optional `sentence-transformers` package and its Torch/model stack were not installed. LTM unit tests use injected embedders.

## Existing provider attempts

Two full40 runs are staged locally and were left untouched during closeout work. Both use the retired `llama-3.1-8b-instant` model and report 0/120 successes, `LLM_FAILURE` for every run, and no tool calls or token usage. Their JSONL does not retain the provider error, so the exact cause is unknown. Preserve them as failed attempts; do not describe them as measurements of agent task quality.

## Remaining closeout work

1. Resolve the failed three-task compatibility gate; details are in `docs/model-compatibility-report.md`.
2. After a model passes, correct live injection targeting, runtime canary handling, and configuration-safe resume.
3. Run the fixed portfolio experiment profile within the 120-run and USD 5 limits.
4. Verify the local Docker, auth, SSE, and trace-view path with the selected model.
5. Publish generated reports and update portfolio-facing docs from measured evidence.

No live-provider call, frozen task/grader edit, deployment, or staged-result edit was made for this status reconciliation.

## Model pilot update — 2026-12-21

The pilot used the two currently supported GPT-OSS candidates. Neither passes the fixed three-task gate: the dependency task budget-exceeded or returned a wrong answer. The task, grader, and database remain frozen. A one-time m7-v5 Planner prompt adjustment and synthetic cassette regeneration were recorded; all results are retained. No default model or price was changed. The closeout is stopped at model compatibility pending a targeted failure analysis.

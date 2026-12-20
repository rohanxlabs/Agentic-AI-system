# Model compatibility pilot

Status: **pilot gate not passed**. Recorded 2026-12-21.

## Method

The fixed pilot used `t1-calculator-001`, `t1-kb-001`, and `t2-sql-calc-001`, with full mode, reliability on, zero injected faults, seed 7, and concurrency 1. The frozen task and grader suite remained unchanged. A targeted m7-v5 follow-up reran the dependency task once with the fallback model.

## Results

| Model and report suite | Graded pilot outcomes | Observation |
|---|---:|---|
| `openai/gpt-oss-20b`, m7-v4 | 3/3 | SQL-to-calculator run was partial with `BUDGET_EXCEEDED` at 90 seconds despite a grader-matching answer. |
| `openai/gpt-oss-120b`, m7-v4 | 2/3 | SQL-to-calculator run failed with `BUDGET_EXCEEDED` at 90 seconds. |
| `openai/gpt-oss-20b`, m7-v5 | 2/3 | The dependency task again failed with `BUDGET_EXCEEDED` at 90 seconds. |
| `openai/gpt-oss-120b`, m7-v5 | 2/3 | The dependency task failed with `LLM_FAILURE`; the trace ends in `LLMBadResponse`. |
| `openai/gpt-oss-120b`, m7-v5, targeted dependency rerun | 0/1 | Run status was success, but the answer was `0.24` and failed the frozen `2.4` grader. The step summary was revised but remained unresolved. |

Generated reports and JSONL are retained under `evals/results/core20-full-seed7-20261220-193059/`, `193413/`, `194145/`, `194421/`, and `195338/`. These are pilot and diagnostic evidence only, not a benchmark comparison. The initial failed responses did not retain a provider error message; no provider error is inferred from the `LLMBadResponse` type alone.

## Compatibility findings

- Both candidates can return structured planner, critic, and final-answer JSON and can call the local tools on these tasks.
- Neither candidate passes the three-task gate consistently. The dependency task exposes incorrect SQL schema assumptions, blocked SQL attempts, repeated tool calls, incorrect step work, unresolved critique, budget exhaustion, or a wrong final answer.
- The Planner prompt was narrowed once after the first pilot. This was recorded as m7-v5; comparisons across m7-v4 and m7-v5 are not valid. The prompt change improved step count on the simple primary-model cases but did not resolve the dependency task.
- Current evaluation cost totals are `n/a` because pricing configuration remains null. No benchmark execution was started.

## Decision and remaining work

Do not select either model as the default based on these runs. Do not start the portfolio benchmark or live injection experiment until the dependency task passes with a successful run status and its frozen grader. The next code change needs a separate failure analysis of step scope, tool-loop behavior, and critique handling, followed by a fresh dated prompt version and a complete pilot rerun. Preserve all existing pilot records.

Offline acceptance remains green: Ruff, format, mypy, pytest, eval validation, freeze verification, and synthetic smoke replay pass. This report does not establish general model compatibility or security efficacy.

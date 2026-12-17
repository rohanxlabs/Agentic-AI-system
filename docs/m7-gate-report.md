# M7 GATE-3 report

## Changed

- Added forty schema-validated tasks (15 T1, 15 T2, 10 T3, including four unanswerable). SQL and calculator targets are generated deterministically from `evals/fixtures/seed.sqlite`; the generated task files are committed with the implementation.
- Added six graders that inspect only `RunResult.answer` and `answerable`; every grader has positive and near-miss negative self-tests. KB expected answers and citations are listed in [evals/REVIEW.md](../evals/REVIEW.md).
- Added smoke/core20 selections, a CLI with the M7 flags, append-only/resumable JSONL output, Wilson 95% report generation, and hash freeze tooling.
- Recorded ten smoke tasks using `ScriptedLLM` through `CassetteLLM` record mode. The cassette manifest and replay reports are labelled `SYNTHETIC — NOT A RESULT`. They check harness plumbing only.
- Added smoke replay under pytest, so `scripts/check.sh` exercises offline cassette replay without network access.

## Left for owner review

- Review all task goals, expected answers, and grader contracts before approving the suite.
- Do not invoke `python -m evals.freeze --write` yet. `evals/FROZEN.sha256` is intentionally absent until GATE-3 approval.
- The `injection` runner choice is reserved for the M8 injection suite; nonzero `--fault-rate` is likewise rejected until M8.

## Checks

- Pre-flight baseline: clean working tree; `scripts/check.sh` passed with 234 tests.
- `python -m evals.validate`: 40 tasks; T1=15, T2=15, T3=10; unanswerable=4; all grader self-tests passed.
- `python -m evals.run --suite smoke --replay`: 10/10 graded runs passed; output marked synthetic and stored under ignored `evals/results/tmp/`.
- `scripts/check.sh`: Ruff check and format passed; mypy passed; pytest passed (250 tests).

## Risks and uncertainty

- Smoke responses are constructed from task contracts. Their scores are intentionally synthetic and provide no evidence about model answer quality.
- T3 includes a deliberately conflicting shipping estimate in the order-handling KB document to exercise cross-document conflict reporting. The KB review table cites both source lines for owner inspection.
- No provider, web search, or live collector was contacted; no direct dependency was added.

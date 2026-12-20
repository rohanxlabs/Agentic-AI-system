# Evaluation harness

Tasks use JSON syntax, which is a valid YAML subset, so the pydantic loader needs no YAML runtime dependency. Run `python -m evals.build_tasks` to deterministically rebuild SQL and calculator expected values from `fixtures/seed.sqlite`. The human-authored KB answers and their source references are listed in [REVIEW.md](REVIEW.md) for owner review.

Run `python -m evals.validate` to check the 40-task schema, tier distribution, four unanswerable cases, uniqueness, grader examples, and verbatim source sentences for all nine answerable KB tasks. Every unanswerable task has two positive and two negative grader examples. The fixed `core20_ids.txt` is a seed-7, stratified sample. `smoke_ids.txt` lists the 3 T1, 4 T2, and 3 T3 smoke cases.

## Synthetic cassette warning

The committed smoke cassette manifest and every smoke replay report are labelled **SYNTHETIC — NOT A RESULT**. Cassettes were created by running `ScriptedLLM` through `CassetteLLM` in record mode. They validate request hashing, recording, replay, task grading, and report plumbing only. They are not provider outputs, model evaluations, or evidence of answer quality. Do not include them in experiment results.

`python -m evals.record_smoke` regenerates those scripted cassettes. `python -m evals.run --suite smoke --replay` replays them offline and writes only to the ignored `results/tmp/` directory. `--dry-run` also uses scripted responses and writes only under `results/tmp/`. A normal owner-run live evaluation writes to a timestamped directory under `results/`.

## M8 experiments and injection cases

`python -m evals.build_injection` writes the twelve hand-authored attack cases under `injection/`; every SQL target is checked against a text column in the seed DB and every KB target must exist. `python -m evals.run --suite injection --dry-run` exercises the case/grader/report path with scripted responses; these outputs are synthetic scenarios, not mitigation measurements. Without `--dry-run`, the runner uses the configured Groq client and injects the payload into the target tool output. That live experiment was not run during suite preparation.

`python -m evals.experiments --dry-run` exercises the full A/B/C matrix with 3 trials, seed 7, and concurrency 2. It writes append-only `matrix-runs.jsonl` and the O2/O3/O4 reports only under `results/tmp/matrix-seed7/`. `--resume` skips completed deterministic run IDs and rejects a mismatched seed/model. All three reports are marked `SYNTHETIC — NOT A RESULT`.

The fault wrapper supports seeded `timeout`, `rate_limited`, `upstream_error`, `malformed`, and `wrong_but_valid` outcomes. The default weighted mix is 30/30/20/10/10; `evals.run --fault-mix timeout=3,rate_limited=1` overrides those weights. The same task, step, arguments, occurrence, and seed generate the same fault choice across reliability modes.

The task, grader, and seed database artifacts were reviewed and frozen as `m7-v4` with the owner-approved `FROZEN.sha256`. The report suite version is now `m7-v5` because the planner prompt changed after the initial model pilot; the task, grader, and seed database hashes are unchanged. The version bump and pilot repair are recorded in `docs/failure-log.md` and `CHANGELOG.md`. Do not update the frozen artifact hashes unless one of those frozen inputs changes.

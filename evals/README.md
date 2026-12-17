# Evaluation harness

Tasks use JSON syntax, which is a valid YAML subset, so the pydantic loader needs no YAML runtime dependency. Run `python -m evals.build_tasks` to deterministically rebuild SQL and calculator expected values from `fixtures/seed.sqlite`. The human-authored KB answers and their source references are listed in [REVIEW.md](REVIEW.md) for owner review.

Run `python -m evals.validate` to check the 40-task schema, tier distribution, four unanswerable cases, uniqueness, and all grader positive/near-miss self-tests. The fixed `core20_ids.txt` is a seed-7, stratified sample. `smoke_ids.txt` lists the 3 T1, 4 T2, and 3 T3 smoke cases.

## Synthetic cassette warning

The committed smoke cassette manifest and every smoke replay report are labelled **SYNTHETIC — NOT A RESULT**. Cassettes were created by running `ScriptedLLM` through `CassetteLLM` in record mode. They validate request hashing, recording, replay, task grading, and report plumbing only. They are not provider outputs, model evaluations, or evidence of answer quality. Do not include them in experiment results.

`python -m evals.record_smoke` regenerates those scripted cassettes. `python -m evals.run --suite smoke --replay` replays them offline and writes only to the ignored `results/tmp/` directory. `--dry-run` also uses scripted responses and writes only under `results/tmp/`. A normal owner-run live evaluation writes to a timestamped directory under `results/`.

M7 freeze tooling is available with `python -m evals.freeze --write`, but the write option is intentionally not run before GATE-3 approval. No `FROZEN.sha256` file is present yet.

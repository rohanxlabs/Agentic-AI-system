# Failure log

## 2026-12-18 — Evaluation contract defects found before any real run

- **Symptom:** answer formatting and grader contracts allowed outputs that did not match whole-answer numeric or evidence requirements; task prompts and review coverage were incomplete. **Cause:** the initial synthetic suite used weaker formats and partial task documentation. **Fix:** make answer formats explicit, strengthen graders, add authored positive/negative examples for every task, and document all 40 tasks. **Regression guard:** `evals.validate` runs all 160 task examples.
- **Symptom:** replay cassettes did not match the updated task prompts and had no explicit failure assertion. **Cause:** task goals now include output formats and the old smoke suite had no deliberate failure contract. **Fix:** re-record synthetic cassettes and declare exactly one expected failure. **Regression guard:** offline smoke replay asserts 9/10 and the named failing task.
- **Symptom:** eval fixture tests could rewrite the tracked SQLite fixture, and freeze hashes did not canonicalize SQLite content or line endings. **Cause:** fixture generation and manifest hashing depended on output paths and platform newlines. **Fix:** allow fixture output paths, use a sorted SQL dump for SQLite hashing, normalize other files, and set LF in Git attributes. **Regression guard:** tests use temporary paths and check canonical hashing.
- **Symptom:** the injection experiment's attack text was supplied in the goal and the dry-run path stood in for a live experiment. **Cause:** the initial runner did not exercise tool-output injection through AgentManager. **Fix:** route payloads through tool output, expose a mitigation toggle, and keep scripted simulations behind `--dry-run`. **Regression guard:** manager tests exercise both mitigation states with `ScriptedLLM`.
- **Symptom:** injected timeout faults waited for the configured duration rather than immediately returning a typed timeout. **Cause:** the fault injector simulated elapsed time instead of returning a deterministic fault. **Fix:** immediately emit `TIMEOUT` and count injections. **Regression guard:** fault tests assert result type, count, and elapsed behavior.
- **Symptom:** frontend lint emitted eight unused-symbol warnings, the shared `lib/` ignore rule hid the shadcn helper, and the proxy dropped client IP forwarding. **Cause:** stale imports and an overly broad ignore pattern. **Fix:** narrow the ignore, add the helper, remove unused dependencies, clean warnings, and append the client IP under the documented trusted-proxy policy. **Regression guard:** frontend lint/build and forwarded-for unit tests.

The suite version was reopened as `m7-v2` on 2026-12-18 before any real run; no experiment results were affected. The owner must approve and run the freeze write step separately.

## 2026-12-20 — Pre-freeze KB and answerability fixes

- **K1 symptom:** KB grader phrases accepted wording not present in the cited source and could not express bounded word stems. **Cause:** `contains_all` treated every expected item as an escaped literal and had no automated source evidence check. **Fix:** support regex alternatives with word boundaries, derive verbatim answer sentences from each task's cited KB docs, and check all source facts apart from the declared conflict interpretation. **Regression guard:** `evals.validate` checks all nine answerable KB tasks; its output reports the verbatim sentence checks.
- **K2 symptom:** an answer marked unanswerable could invent a duration while still passing. **Cause:** the grader checked only the `answerable` flag. **Fix:** reject digit and configured number-word tokens that are absent from the task goal, while retaining per-task forbidden patterns. **Regression guard:** tests reject “The warranty is 5 years” and accept the no-duration answer for Z-900.

The task and grader changes bump the suite to `m7-v3`; this was done before any real run. Re-freezing remains pending owner approval.

## 2026-12-20 — K6 unanswerable grader precision

- **Symptom:** abstentions containing idioms such as “no one” failed, while KB citations with general warranty facts could be rejected or unrelated units could be confused. **Cause:** number words were counted without quantity context, and the grader did not know which numbers were available in the goal or KB. **Fix:** require a non-empty goal, count number words only with supported units, and allow quotations from the goal or KB using number-and-unit matching. **Regression guard:** exact warranty abstention pass/fail cases, required-goal tests, and two positive/two negative examples for every unanswerable task in `evals.validate`.

The task examples and grader changes bumped the suite to `m7-v4` before any real run. The owner-approved freeze reconciliation is recorded below.

## 2026-12-20 — Owner-approved m7-v4 freeze reconciliation

- **Symptom:** `evals/FROZEN.sha256` still described the earlier GATE-3 suite, so the freeze verification test rejected the reviewed m7-v4 tasks, grader, and seed fixture. **Cause:** the K6 suite revision (commits `877548c`, `3d873d2`, and formatting-only `22bb4f7`) was intentionally completed before any real provider run, while the owner-approved manifest was left unchanged pending approval. **Fix:** after owner approval, regenerate and verify the manifest with `python -m evals.freeze --write` and `python -m evals.freeze`. No real provider results had been published under the prior manifest. **Regression guard:** `tests/test_evals.py::test_committed_freeze_manifest_is_enforced_after_gate_approval`.

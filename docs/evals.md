# Evaluation methodology

The 40-task suite has 15 T1, 15 T2, and 10 T3 tasks. SQL and calculator targets are generated from the deterministic seed fixture. KB facts are checked against their cited documents; `python -m evals.validate` runs task examples and checks verbatim source sentences for all nine answerable KB tasks.

## Unanswerable grading

An unanswerable task must be graded with its non-empty goal. The answer must have `answerable=false`. Digits are accepted when present in the goal or local KB. Number words from one through ten, twelve, hundred, and thousand count only when they form a quantity with a supported unit such as year, month, week, day, hour, minute, percent, dollar, rupee, unit, or item. This leaves idioms such as “no one,” “anyone,” “someone,” and “one can” uncounted.

KB quantities are matched by both number and unit. The general warranty fact “one-year” allows “1 year” in an abstention about the Z-900, while the unrelated shipping estimate “5 business days” does not allow “5 years.” Per-task forbidden patterns remain active.

The four unanswerable tasks each include two positive and two negative examples. `evals.validate` checks them alongside all other grader examples. The synthetic cassettes validate replay plumbing only and are not model results.

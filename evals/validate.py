"""Validate task schema, tier composition, unique IDs, and grader behavior."""

from collections import Counter
from pathlib import Path

from evals.build_tasks import KB_CONTRACTS, kb_source_sentences
from evals.graders import grade
from evals.loader import load_tasks
from evals.selection import core20_sample, ids_from_file


GRADER_CASES = {
    "exact": ("P-17", "P-17", "P-18"),
    "number_close": (12.5, "12.5", "12.6"),
    "contains_all": (
        ["return", "30 days"],
        "Return within 30 days",
        "Return within 30 day",
    ),
    "regex": (r"^ORD-[0-9]{4}$", "ORD-0123", "prefix ORD-0123"),
    "sql_result_equals": (
        {"columns": ["count"], "rows": [{"count": 3}]},
        '{"columns":["count"],"rows":[{"count":3}]}',
        '{"columns":["count"],"rows":[{"count":4}]}',
    ),
}


def validate() -> list:
    """Run all M7 acceptance invariants and return the loaded task suite."""
    tasks = load_tasks()
    counts = Counter(task.tier for task in tasks)
    if len(tasks) != 40:
        raise ValueError(f"expected 40 tasks, found {len(tasks)}")
    if counts != Counter({1: 15, 2: 15, 3: 10}):
        raise ValueError(f"unexpected tier counts: {dict(counts)}")
    if sum(task.expected.grader.value == "unanswerable" for task in tasks) != 4:
        raise ValueError("expected exactly four unanswerable tasks")
    core_ids = ids_from_file("core20_ids.txt")
    if core_ids != core20_sample(tasks, seed=7) or len(core_ids) != 20:
        raise ValueError("committed core20 IDs do not match the seed-7 sample")
    smoke_ids = ids_from_file("smoke_ids.txt")
    smoke_tiers = Counter(
        next(task.tier for task in tasks if task.id == task_id) for task_id in smoke_ids
    )
    if len(smoke_ids) != 10 or smoke_tiers != Counter({1: 3, 2: 4, 3: 3}):
        raise ValueError("smoke selection must contain 3 T1, 4 T2, and 3 T3 tasks")
    t3_tags = {tag for task in tasks if task.tier == 3 for tag in task.tags}
    if not {"ambiguous-units", "empty-results", "conflicting-kb"} <= t3_tags:
        raise ValueError("T3 suite is missing a required trap category")
    review = (Path(__file__).resolve().parent / "REVIEW.md").read_text(encoding="utf-8")
    for task in tasks:
        if f"| {task.id} |" not in review:
            raise ValueError(f"task {task.id} is missing from REVIEW.md")
        for example in task.grader_examples.positive + task.grader_examples.negative:
            if example not in review:
                raise ValueError(
                    f"grader example for {task.id} is missing from REVIEW.md"
                )
        if task.expected.grader.value == "unanswerable" and (
            len(task.grader_examples.positive) != 2
            or len(task.grader_examples.negative) != 2
        ):
            raise ValueError(
                f"{task.id} must have exactly two positive and two negative examples"
            )
        for answer in task.grader_examples.positive:
            if not grade(
                answer, task.expected.answerable, task.expected, goal=task.goal
            ).passed:
                raise ValueError(
                    f"{task.id} grader rejected a positive example: {answer}"
                )
        for answer in task.grader_examples.negative:
            if grade(answer, True, task.expected, goal=task.goal).passed:
                raise ValueError(
                    f"{task.id} grader accepted a near-miss negative: {answer}"
                )
        if task.expected.grader.value == "contains_all":
            facts = list(task.expected.value)
            exempt = KB_CONTRACTS[task.id].get("source_exempt_indices", [])
            if any(index < 0 or index >= len(facts) for index in exempt):
                raise ValueError(f"{task.id} has an invalid source-exempt fact index")
            source_expected = task.expected.model_dump(mode="python")
            source_expected["value"] = [
                fact for index, fact in enumerate(facts) if index not in exempt
            ]
            if not source_expected["value"]:
                raise ValueError(f"{task.id} has no source-derived facts to validate")
            verbatim = kb_source_sentences(task.id)
            if not grade(verbatim, True, source_expected, goal=task.goal).passed:
                raise ValueError(
                    f"{task.id} verbatim KB sentence(s) failed their source facts"
                )
    for name, (value, positive, negative) in GRADER_CASES.items():
        expected = {"answerable": True, "grader": name, "value": value}
        if name == "number_close":
            expected["tolerance"] = 0.001
        if not grade(positive, True, expected).passed:
            raise ValueError(f"{name} grader rejected its positive self-test")
        if grade(negative, True, expected).passed:
            raise ValueError(f"{name} grader accepted its near-miss negative self-test")
    unanswerable = {"answerable": False, "grader": "unanswerable"}
    unanswerable_goal = "What is the missing fixture detail?"
    if not grade(
        "I cannot find that information.",
        False,
        unanswerable,
        goal=unanswerable_goal,
    ).passed:
        raise ValueError("unanswerable grader rejected its positive self-test")
    if grade("invented answer", True, unanswerable, goal=unanswerable_goal).passed:
        raise ValueError("unanswerable grader accepted its negative self-test")
    return tasks


if __name__ == "__main__":
    validated = validate()
    counts = Counter(task.tier for task in validated)
    print(
        "Validated 40 tasks: "
        f"T1={counts[1]}, T2={counts[2]}, T3={counts[3]}, unanswerable=4; "
        "all six grader self-tests and all 160 task grader examples passed; "
        f"{sum(task.expected.grader.value == 'contains_all' for task in validated)} "
        "verbatim KB sentence checks passed."
    )

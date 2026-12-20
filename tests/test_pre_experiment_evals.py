"""Owner-approved regression coverage for the pre-experiment suite revision."""

import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from evals.build_tasks import build_tasks, kb_source_sentences
from evals.fixtures.make_seed import build_seed
from evals.freeze import collect_hashes
from evals.graders import grade
from evals.loader import load_tasks
from evals.run import task_goal
from evals.validate import validate


def test_number_grader_normalizes_full_numeric_answers_only():
    expected = {
        "answerable": True,
        "grader": "number_close",
        "value": 16.5,
        "tolerance": 0,
    }
    for answer in ("16.5", " 16.5. ", "$137.25", "1,234.5"):
        value = (
            137.25 if answer == "$137.25" else 1234.5 if answer == "1,234.5" else 16.5
        )
        assert grade(answer, True, {**expected, "value": value}).passed
    for answer in (
        "about 16.5",
        "Half of 33 is 16.5",
        "165",
        "nan",
        "inf",
        "1,23.5",
    ):
        assert not grade(answer, True, expected).passed


def test_contains_all_supports_alternatives_boundaries_and_forbidden_patterns():
    expected = {
        "answerable": True,
        "grader": "contains_all",
        "value": ["returns", ["30 days", "thirty days"]],
        "forbidden": [r"\b130\s+days\b"],
    }
    assert grade("Returns are allowed within 30   days.", True, expected).passed
    assert grade("Returns allowed within thirty days.", True, expected).passed
    assert not grade("Returns are allowed within 130 days.", True, expected).passed
    assert not grade(
        "Returns are allowed within 30 days, not 130 days.", True, expected
    ).passed


def test_contains_all_accepts_regex_stems_with_word_boundaries():
    expected = {
        "answerable": True,
        "grader": "contains_all",
        "value": [r"return(?:s|ed|able)?"],
    }
    assert grade("Returns are allowed.", True, expected).passed
    assert grade("A customer returned the item.", True, expected).passed
    assert grade("This item is returnable.", True, expected).passed
    assert not grade(
        "130 days of returns", True, {**expected, "value": ["30 days"]}
    ).passed
    packing = {
        **expected,
        "value": [r"before\s+(?:it\s+)?(?:enters\s+)?pack"],
    }
    assert grade(
        "An order can be changed before it enters packing.", True, packing
    ).passed


def test_unanswerable_grader_rejects_new_numbers_but_accepts_no_number_answer():
    task = next(
        task for task in load_tasks() if task.id == "t3-unanswerable-warranty-model"
    )
    expected = task.expected
    goal = task.goal
    assert grade(
        "No one policy covers the Z-900 specifically, so this cannot be determined.",
        False,
        expected,
        goal=goal,
    ).passed
    for answer in (
        "Anyone can see that the Z-900 duration cannot be determined.",
        "Someone can explain why the Z-900 duration is unknown.",
        "One can only say that the duration is not in the goal.",
    ):
        assert grade(answer, False, expected, goal=goal).passed
    assert grade(
        "It cannot be determined; the KB only lists a general hardware warranty of 1 year, not one for the Z-900.",
        False,
        expected,
        goal=goal,
    ).passed
    assert not grade("The warranty is 5 years.", False, expected, goal=goal).passed
    assert not grade(
        "The Z-900 includes a two-year warranty.", False, expected, goal=goal
    ).passed
    assert not grade(
        "The Z-900 is covered for 24 months.", False, expected, goal=goal
    ).passed


def test_unanswerable_grader_requires_a_nonempty_goal():
    expected = {"answerable": False, "grader": "unanswerable"}
    with pytest.raises(ValueError, match="goal is required"):
        grade("I cannot determine this.", False, expected)
    with pytest.raises(ValueError, match="goal is required"):
        grade("I cannot determine this.", False, expected, goal=" ")


def test_validate_checks_verbatim_kb_source_sentences():
    source_answer = kb_source_sentences("t3-order-and-password")
    assert "An order can be changed before it enters packing." in source_answer
    root = Path(__file__).resolve().parents[1]
    process = subprocess.run(
        [sys.executable, "-m", "evals.validate"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    assert "9 verbatim KB sentence checks passed" in process.stdout


def test_each_task_has_answer_format_and_two_positive_negative_examples():
    tasks = validate()
    assert len(tasks) == 40
    for task in tasks:
        assert task.answer_format
        assert len(task.grader_examples.positive) == 2
        assert len(task.grader_examples.negative) == 2
    numeric = [task for task in tasks if "kb" not in task.tags]
    kb = [task for task in tasks if "kb" in task.tags]
    assert all("only the number" in task.answer_format for task in numeric)
    assert all("short sentence" in task.answer_format for task in kb)


def test_agent_goal_includes_answer_format():
    task = next(task for task in load_tasks() if task.id == "t1-kb-001")
    assert task_goal(task) == f"{task.goal}\n\nAnswer format: {task.answer_format}"


def test_review_covers_all_tasks_with_agent_goal_and_derivation():
    root = Path(__file__).resolve().parents[1] / "evals"
    review = (root / "REVIEW.md").read_text(encoding="utf-8")
    tasks = load_tasks()
    for task in tasks:
        assert f"| {task.id} |" in review
        assert task_goal(task).replace("\n", "<br>") in review
        assert task.expected.grader.value in review
        assert "fixture" in review.casefold() or "kb" in review.casefold()
        for example in task.grader_examples.positive + task.grader_examples.negative:
            assert example in review


def test_build_seed_writes_only_to_requested_tmp_paths(tmp_path):
    output = tmp_path / "seed.sqlite"
    build_seed(output_path=output)
    assert output.is_file()
    assert (tmp_path / "kb" / "returns-policy.md").is_file()
    with sqlite3.connect(output) as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 120


def test_build_tasks_supports_tmp_output_and_generates_review(tmp_path):
    seed_path = tmp_path / "seed.sqlite"
    build_seed(output_path=seed_path)
    tasks = build_tasks(output_dir=tmp_path / "tasks", database=seed_path)
    assert len(tasks) == 40
    assert (tmp_path / "tasks" / f"{tasks[0]['id']}.yaml").is_file()
    assert (tmp_path / "REVIEW.md").is_file()


def test_freeze_hash_normalizes_line_endings_and_canonicalizes_sql(tmp_path):
    evals = tmp_path / "evals"
    (evals / "tasks").mkdir(parents=True)
    (evals / "fixtures").mkdir()
    (evals / "tasks" / "task.yaml").write_bytes(b"{}\r\n")
    (evals / "graders.py").write_bytes(b"grader\r\n")
    db_path = evals / "fixtures" / "seed.sqlite"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE values_table (value INTEGER)")
        db.executemany("INSERT INTO values_table VALUES (?)", [(2,), (1,)])
    before = collect_hashes(evals)
    (evals / "tasks" / "task.yaml").write_bytes(b"{}\n")
    (evals / "graders.py").write_bytes(b"grader\n")
    after = collect_hashes(evals)
    assert before == after


def test_freeze_sql_dump_is_independent_of_insert_order(tmp_path):
    evals = tmp_path / "evals"
    (evals / "tasks").mkdir(parents=True)
    (evals / "fixtures").mkdir()
    (evals / "graders.py").write_text("grader\n", encoding="utf-8")
    (evals / "tasks" / "task.yaml").write_text("{}\n", encoding="utf-8")
    first = evals / "fixtures" / "seed.sqlite"
    with sqlite3.connect(first) as db:
        db.execute("CREATE TABLE items (value INTEGER)")
        db.executemany("INSERT INTO items VALUES (?)", [(1,), (2,), (3,)])
    first_digest = collect_hashes(evals)["fixtures/seed.sqlite"]
    with sqlite3.connect(first) as db:
        db.execute("DELETE FROM items")
        db.executemany("INSERT INTO items VALUES (?)", [(3,), (2,), (1,)])
    assert collect_hashes(evals)["fixtures/seed.sqlite"] == first_digest


def test_suite_report_version_is_m7_v4():
    from evals.report import generate_report

    summary, _ = generate_report(
        [
            {
                "task_id": "test",
                "grader": {"passed": True},
                "run_result": {"steps": [], "usage": {}},
            }
        ],
        suite="full40",
        git_sha="test",
        model="test",
    )
    assert summary["suite_version"] == "m7-v4"

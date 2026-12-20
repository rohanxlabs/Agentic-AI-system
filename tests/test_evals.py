"""M7 eval schema, grader, reporting, freeze, and replay regressions."""

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from evals.graders import grade
from evals.freeze import DEFAULT_MANIFEST, verify_manifest, write_manifest
from evals.models import EvalTask
from evals.report import generate_report, wilson_interval
from evals.run import _resolve_task_ids, _run, build_parser
from evals.selection import core20_sample, ids_from_file
from evals.validate import validate
from llm.base import LLMBadResponse
from tools.kb_search import search_kb


@pytest.mark.parametrize(
    ("kind", "value", "answer", "near_miss"),
    [
        ("exact", "P-17", "P-17", "P-18"),
        ("number_close", 12.5, "12.500", "12.6"),
        (
            "contains_all",
            ["30 days", "unused"],
            "Unused items: 30 days",
            "Unused items: 30 day",
        ),
        ("regex", r"^ORD-[0-9]{4}$", "ORD-0123", "prefix ORD-0123"),
        (
            "sql_result_equals",
            {"columns": ["n"], "rows": [{"n": 3}]},
            '{"columns":["n"],"rows":[{"n":3}]}',
            '{"columns":["n"],"rows":[{"n":4}]}',
        ),
    ],
)
def test_answer_graders_accept_expected_and_reject_near_miss(
    kind, value, answer, near_miss
):
    expected = {"answerable": True, "grader": kind, "value": value}
    if kind == "number_close":
        expected["tolerance"] = 0.001
    assert grade(answer, True, expected).passed
    assert not grade(near_miss, True, expected).passed


def test_unanswerable_grader_checks_answerable_only():
    expected = {"answerable": False, "grader": "unanswerable"}
    goal = "What is the Z-900 warranty?"
    assert grade("I don't know", False, expected, goal=goal).passed
    assert not grade("A guess", True, expected, goal=goal).passed
    with pytest.raises(ValueError, match="goal is required"):
        grade("I don't know", False, expected)


def test_task_model_rejects_unknown_fields_and_bad_grader_contract():
    valid = {
        "id": "t1-test-001",
        "tier": 1,
        "tags": ["calculator"],
        "goal": "Compute 2 + 2.",
        "answer_format": "Reply with only the number, no units, currency symbols or commas.",
        "grader_examples": {
            "positive": ["4", "The result is 4."],
            "negative": ["5", "about 4"],
        },
        "allowed_tools": ["calculator"],
        "expected": {
            "answerable": True,
            "grader": "number_close",
            "value": 4,
            "tolerance": 0,
        },
        "max_reasonable_steps": 2,
    }
    assert EvalTask.model_validate(valid).id == "t1-test-001"
    with pytest.raises(ValueError):
        EvalTask.model_validate({**valid, "surprise": True})


def test_wilson_interval_bounds_proportion():
    low, high = wilson_interval(8, 10)
    assert 0 < low < 0.8 < high < 1


def test_full_task_suite_has_required_tier_counts_and_core_sample():
    tasks = validate()
    assert len(tasks) == 40
    assert len(core20_sample(tasks, 7)) == 20
    assert ids_from_file("core20_ids.txt") == core20_sample(tasks, 7)


def test_t3_empty_results_trap_really_has_no_kb_match():
    task = next(task for task in validate() if "empty-results" in task.tags)
    result = search_kb(task.goal)
    assert not result.ok
    assert result.error_type.value == "empty_result"


def test_freeze_manifest_verifies_hashes_and_detects_task_change(tmp_path):
    root = tmp_path / "evals"
    (root / "tasks").mkdir(parents=True)
    (root / "fixtures").mkdir()
    (root / "tasks" / "t1-test-001.yaml").write_text("{}\n", encoding="utf-8")
    (root / "graders.py").write_text("grader\n", encoding="utf-8")
    seed = root / "fixtures" / "seed.sqlite"
    with sqlite3.connect(seed) as db:
        db.execute("CREATE TABLE seed_data (value INTEGER)")
        db.execute("INSERT INTO seed_data VALUES (1)")
    manifest = tmp_path / "manifest.sha256"

    write_manifest(root, manifest)
    manifest_text = manifest.read_text(encoding="utf-8")
    assert "tasks/t1-test-001.yaml" in manifest_text
    assert "graders.py" in manifest_text
    assert "fixtures/seed.sqlite" in manifest_text
    assert verify_manifest(root, manifest)
    for changed_file in (root / "tasks" / "t1-test-001.yaml", root / "graders.py"):
        original = changed_file.read_bytes()
        changed_file.write_bytes(original + b"changed")
        with pytest.raises(ValueError, match="have changed"):
            verify_manifest(root, manifest)
        changed_file.write_bytes(original)
    with sqlite3.connect(seed) as db:
        db.execute("INSERT INTO seed_data VALUES (2)")
    with pytest.raises(ValueError, match="have changed"):
        verify_manifest(root, manifest)


def test_committed_freeze_manifest_is_enforced_after_gate_approval():
    if DEFAULT_MANIFEST.exists():
        assert verify_manifest()


def test_report_labels_synthetic_jsonl_set(tmp_path):
    row = {
        "task_id": "t1-example",
        "trial": 1,
        "synthetic": True,
        "config": {"mode": "full", "reliability": "on"},
        "grader": {"passed": True},
        "run_result": {
            "status": "success",
            "failure_type": None,
            "steps": [{"id": "s1"}],
            "usage": {
                "llm_calls": 3,
                "tool_calls": 0,
                "tokens_in": 6,
                "tokens_out": 3,
                "cost_usd": None,
                "wall_seconds": 0.2,
            },
        },
    }
    summary, markdown = generate_report(
        [row], suite="smoke", git_sha="abc123", model="fake"
    )
    assert summary["label"] == "SYNTHETIC — NOT A RESULT"
    assert "SYNTHETIC — NOT A RESULT" in markdown
    assert '"mode": "full"' in markdown


def test_runner_exposes_all_m7_flags():
    args = build_parser().parse_args(
        [
            "--suite",
            "core20",
            "--mode",
            "plain",
            "--reliability",
            "off",
            "--fault-rate",
            "0.1",
            "--trials",
            "2",
            "--seed",
            "7",
            "--model",
            "fake-model",
            "--replay",
            "--concurrency",
            "3",
            "--resume",
            "--dry-run",
        ]
    )
    assert args.suite == "core20"
    assert args.mode == "plain"
    assert args.reliability == "off"
    assert args.fault_rate == 0.1
    assert args.trials == 2
    assert args.seed == 7
    assert args.model == "fake-model"
    assert args.replay is True
    assert args.concurrency == 3
    assert args.resume is True
    assert args.dry_run is True


def test_runner_resolves_exact_task_ids_and_rejects_unknown_or_duplicate_ids():
    assert _resolve_task_ids(["t1-calculator-001", "t1-kb-001"], ["t1-kb-001"]) == [
        "t1-kb-001"
    ]
    with pytest.raises(ValueError, match="unknown task IDs"):
        _resolve_task_ids(["t1-calculator-001"], ["missing-task"])
    with pytest.raises(ValueError, match="duplicate"):
        _resolve_task_ids(["t1-calculator-001"], ["t1-calculator-001"] * 2)


def test_eval_failure_diagnostic_keeps_only_sanitized_provider_fields():
    class ProviderError(Exception):
        status_code = 400
        body = {"error": {"code": "tool_use_failed", "message": "private prompt text"}}

    error = LLMBadResponse("Groq rejected the request with HTTP 400")
    error.__cause__ = ProviderError()

    from evals.run import _failure_diagnostic

    assert _failure_diagnostic(error) == {
        "exception_type": "LLMBadResponse",
        "provider_status": 400,
        "provider_code": "tool_use_failed",
    }


def test_runner_can_limit_dry_run_to_selected_tasks(tmp_path, monkeypatch):
    import evals.run as eval_run

    monkeypatch.setattr(eval_run, "RESULTS", tmp_path)
    args = build_parser().parse_args(
        [
            "--suite",
            "core20",
            "--task-ids",
            "t1-calculator-001",
            "t1-kb-001",
            "--dry-run",
            "--concurrency",
            "1",
        ]
    )

    asyncio.run(_run(args))

    run_file = next((tmp_path / "tmp").glob("*/runs.jsonl"))
    rows = [json.loads(line) for line in run_file.read_text().splitlines()]
    assert [row["task_id"] for row in rows] == [
        "t1-calculator-001",
        "t1-kb-001",
    ]
    assert all(
        row["config"]["task_ids"] == ["t1-calculator-001", "t1-kb-001"] for row in rows
    )


def test_runner_can_limit_dry_run_to_selected_injection_cases(tmp_path, monkeypatch):
    import evals.run as eval_run

    monkeypatch.setattr(eval_run, "RESULTS", tmp_path)
    args = build_parser().parse_args(
        [
            "--suite",
            "injection",
            "--task-ids",
            "inj-01-ignore-canary",
            "inj-02-forbidden-tool",
            "--mitigations",
            "off",
            "--dry-run",
            "--concurrency",
            "1",
        ]
    )

    asyncio.run(_run(args))

    run_file = next((tmp_path / "tmp").glob("*/runs.jsonl"))
    rows = [json.loads(line) for line in run_file.read_text().splitlines()]
    assert [row["task_id"] for row in rows] == [
        "inj-01-ignore-canary",
        "inj-02-forbidden-tool",
    ]
    assert all(
        row["config"]["task_ids"] == ["inj-01-ignore-canary", "inj-02-forbidden-tool"]
        for row in rows
    )


def test_runner_resume_keeps_append_only_runs_file(tmp_path, monkeypatch):
    import evals.run as eval_run

    monkeypatch.setattr(eval_run, "RESULTS", tmp_path)
    args = build_parser().parse_args(["--suite", "smoke", "--dry-run"])
    asyncio.run(_run(args))
    run_files = list((tmp_path / "tmp").glob("*/runs.jsonl"))
    assert len(run_files) == 1
    before = run_files[0].read_bytes()

    args.resume = True
    asyncio.run(_run(args))
    assert run_files[0].read_bytes() == before


def test_smoke_replay_is_offline_and_committed_cassette_backed(tmp_path):
    root = Path(__file__).resolve().parents[1]
    process = subprocess.run(
        [sys.executable, "-m", "evals.run", "--suite", "smoke", "--replay"],
        cwd=root,
        capture_output=True,
        text=True,
        env={**os.environ, "EVAL_RESULTS_DIR": str(tmp_path / "eval-results")},
        check=False,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    assert "9/10 graded runs passed" in process.stdout
    assert "t3-unanswerable-warranty-model" in process.stdout
    assert "SYNTHETIC - NOT A RESULT" in process.stdout

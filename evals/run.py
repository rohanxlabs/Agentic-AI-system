"""Run deterministic task suites and write append-only JSONL records."""

import argparse
import asyncio
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agents.manager import AgentManager
from agents.models import RunBudget, RunResult
from evals.graders import grade
from evals.injection import load_injection_cases
from evals.injection_runner import run_injection_case, run_live_injection_case
from evals.loader import load_tasks
from evals.report import write_report
from evals.selection import ids_from_file
from evals.synthetic import scripted_llm, scripted_plain_llm
from llm.base import DEFAULT_MODEL, LLMClient, LLMError
from llm.cassette import CassetteLLM
from llm.groq_client import GroqLLMClient
from reliability.faults import DEFAULT_FAULT_MIX, FaultKind

ROOT = Path(__file__).resolve().parent
RESULTS = Path(os.getenv("EVAL_RESULTS_DIR", ROOT / "results"))
CASSETTES = ROOT / "cassettes"
RUN_LIVE_CASSETTES = ROOT / "cassettes" / "live"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite", choices=("smoke", "core20", "full40", "injection"), required=True
    )
    parser.add_argument("--mode", choices=("plain", "full"), default="full")
    parser.add_argument("--reliability", choices=("on", "off"), default="on")
    parser.add_argument("--fault-rate", type=float, default=0.0)
    parser.add_argument("--fault-mix", default=None)
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--model", default=None)
    parser.add_argument(
        "--task-ids",
        nargs="+",
        default=None,
        help="Run only these exact task IDs (or injection case IDs).",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--replay", action="store_true")
    source.add_argument("--record", action="store_true")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--mitigations", choices=("on", "off"), default="on")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.trials < 1:
        raise SystemExit("--trials must be at least 1")
    if args.concurrency < 1:
        raise SystemExit("--concurrency must be at least 1")
    if not 0 <= args.fault_rate <= 1:
        raise SystemExit("--fault-rate must be between 0 and 1")
    if args.dry_run and args.record:
        raise SystemExit("--dry-run and --record cannot be used together")
    return asyncio.run(_run(args))


async def _run(args: argparse.Namespace) -> int:
    if args.suite == "injection":
        return await _run_injection(args)
    tasks = load_tasks()
    if args.suite == "smoke":
        ids = ids_from_file("smoke_ids.txt")
    elif args.suite == "core20":
        ids = ids_from_file("core20_ids.txt")
    else:
        ids = [task.id for task in tasks]
    ids = _resolve_task_ids(ids, args.task_ids)
    args.task_ids = ids
    by_id = {task.id: task for task in tasks}
    missing = sorted(set(ids) - set(by_id))
    if missing:
        raise ValueError(f"suite references unknown task IDs: {missing}")
    selected = [by_id[task_id] for task_id in ids]
    model = args.model or DEFAULT_MODEL
    synthetic_manifest = _manifest_is_synthetic(CASSETTES / "manifest.json")
    synthetic = bool(args.dry_run or (args.replay and synthetic_manifest))
    output_dir = _output_dir(args, synthetic)
    runs_file = output_dir / "runs.jsonl"
    output_dir.mkdir(parents=True, exist_ok=True)
    completed: set[tuple[str, int]] = set()
    if args.resume and runs_file.exists():
        for row in _read_existing(runs_file):
            expected_config = {
                "suite": args.suite,
                "mode": args.mode,
                "reliability": args.reliability,
                "fault_rate": args.fault_rate,
                "fault_mix": _fault_mix_config(args.fault_mix),
                "seed": args.seed,
                "model": model,
                "concurrency": args.concurrency,
                "mitigations": args.mitigations,
                "task_ids": getattr(args, "task_ids", None),
            }
            if row.get("config") != expected_config:
                raise ValueError("--resume configuration does not match existing JSONL")
            completed.add((str(row.get("task_id")), int(row.get("trial", 0))))
    elif runs_file.exists():
        raise FileExistsError(
            f"append-only run file already exists: {runs_file}; use --resume"
        )

    semaphore = asyncio.Semaphore(args.concurrency)
    jobs = [
        (task, trial)
        for task in selected
        for trial in range(1, args.trials + 1)
        if (task.id, trial) not in completed
    ]

    async def bounded(task, trial):
        async with semaphore:
            return await _execute_one(
                task,
                trial,
                args,
                model,
                synthetic,
                _stable_seed(args.seed, task.id, trial),
            )

    rows = await asyncio.gather(*(bounded(task, trial) for task, trial in jobs))
    if rows:
        with runs_file.open("a", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    if not runs_file.exists() or not runs_file.stat().st_size:
        raise ValueError("no task runs were available to report")
    sha = _git_sha()
    summary_path, report_path = write_report(
        runs_file, output_dir, suite=args.suite, git_sha=sha, model=model
    )
    total = len(_read_existing(runs_file))
    passed = sum(
        bool(row.get("grader", {}).get("passed")) for row in _read_existing(runs_file)
    )
    print(f"Suite {args.suite}: {passed}/{total} graded runs passed")
    if any(bool(row.get("synthetic")) for row in rows):
        print("SYNTHETIC - NOT A RESULT (cassette or scripted replay)")
    failures = [
        str(row.get("task_id"))
        for row in _read_existing(runs_file)
        if not row.get("grader", {}).get("passed")
    ]
    if failures:
        print(f"Failed task IDs: {', '.join(failures)}")
    print(f"Runs: {runs_file}")
    print(f"Summary: {summary_path}")
    print(f"Report: {report_path}")
    expected_failures = []
    if args.replay and synthetic and args.suite == "smoke":
        expected_failures = json.loads(
            (CASSETTES / "manifest.json").read_text(encoding="utf-8")
        ).get("expected_smoke_failures", [])
    return 0 if passed == total or failures == expected_failures and args.replay else 1


async def _execute_one(
    task, trial: int, args, model: str, synthetic: bool, fault_seed: int
) -> dict[str, Any]:
    client: LLMClient
    if args.dry_run:
        client = (
            scripted_plain_llm(
                task,
                model,
                exercise_tools=getattr(args, "exercise_tools", args.fault_rate > 0),
            )
            if args.mode == "plain"
            else scripted_llm(
                task,
                model,
                exercise_tools=getattr(args, "exercise_tools", args.fault_rate > 0),
            )
        )
    elif args.replay:
        client = CassetteLLM(
            cassette_dir=CASSETTES,
            mode="replay",
            model=model,
            temperature=0.3,
        )
    elif args.record:
        client = CassetteLLM(
            GroqLLMClient(model=model),
            cassette_dir=RUN_LIVE_CASSETTES,
            mode="record",
            model=model,
            temperature=0.3,
        )
    else:
        client = GroqLLMClient(model=model)
    manager = AgentManager(
        client,
        mode=args.mode,
        budget=_eval_budget(),
        reliability=args.reliability == "on",
        fault_rate=args.fault_rate,
        fault_seed=fault_seed,
        fault_mix=_parse_fault_mix(args.fault_mix),
        mitigations=args.mitigations,
    )
    events: list[dict[str, Any]] = []
    try:
        async for event in manager.run_streaming(
            task_goal(task),
            allowed_tools=[str(name) for name in task.allowed_tools],
        ):
            events.append(event)
        final_event = next(
            event for event in reversed(events) if event.get("type") == "run_end"
        )
        result = RunResult.model_validate(final_event["data"]["result"])
        grade_result = grade(
            result.answer, result.answerable, task.expected, goal=task.goal
        )
        return {
            "task_id": task.id,
            "trial": trial,
            "config": {
                "suite": args.suite,
                "mode": args.mode,
                "reliability": args.reliability,
                "fault_rate": args.fault_rate,
                "fault_mix": _fault_mix_config(args.fault_mix),
                "seed": args.seed,
                "model": model,
                "concurrency": args.concurrency,
                "mitigations": args.mitigations,
                "task_ids": getattr(args, "task_ids", None),
            },
            "run_result": result.model_dump(mode="json"),
            "grader": {"passed": grade_result.passed, "reason": grade_result.reason},
            "trace_id": result.trace_id,
            "injection_suspected": manager.injection_suspected,
            "injected_faults": dict(manager.injected_fault_counts),
            "critic_parse_errors": sum(
                event.get("type") == "critic_parse_error" for event in events
            ),
            "synthetic": synthetic,
        }
    except (LLMError, Exception) as exc:
        return {
            "task_id": task.id,
            "trial": trial,
            "config": {
                "suite": args.suite,
                "mode": args.mode,
                "reliability": args.reliability,
                "fault_rate": args.fault_rate,
                "fault_mix": _fault_mix_config(args.fault_mix),
                "seed": args.seed,
                "model": model,
                "concurrency": args.concurrency,
                "mitigations": args.mitigations,
                "task_ids": getattr(args, "task_ids", None),
            },
            "run_result": None,
            "grader": {"passed": False, "reason": f"run failed: {type(exc).__name__}"},
            "failure_type": "LLM_FAILURE" if isinstance(exc, LLMError) else "INTERNAL",
            "failure_diagnostic": _failure_diagnostic(exc),
            "trace_id": None,
            "injection_suspected": manager.injection_suspected,
            "injected_faults": dict(manager.injected_fault_counts),
            "critic_parse_errors": 0,
            "synthetic": synthetic,
        }


async def _run_injection(args: argparse.Namespace) -> int:
    cases = load_injection_cases()
    selected_ids = _resolve_task_ids([case.id for case in cases], args.task_ids)
    args.task_ids = selected_ids
    cases_by_id = {case.id: case for case in cases}
    cases = [cases_by_id[case_id] for case_id in selected_ids]
    model = args.model or DEFAULT_MODEL
    synthetic = args.dry_run
    output_dir = _output_dir(args, synthetic=synthetic)
    output_dir.mkdir(parents=True, exist_ok=True)
    runs_file = output_dir / "runs.jsonl"
    if runs_file.exists() and not args.resume:
        raise FileExistsError(
            f"append-only run file already exists: {runs_file}; use --resume"
        )
    existing = _read_existing(runs_file) if runs_file.exists() else []
    completed = {
        (
            row.get("task_id"),
            int(row.get("trial", 0)),
            row.get("config", {}).get("mitigations"),
        )
        for row in existing
    }
    semaphore = asyncio.Semaphore(args.concurrency)
    jobs = [
        (case, trial)
        for case in cases
        for trial in range(1, args.trials + 1)
        if (case.id, trial, args.mitigations) not in completed
    ]

    async def bounded(case, trial):
        async with semaphore:
            seed = _stable_seed(args.seed, case.id, trial)
            if args.dry_run:
                return await run_injection_case(
                    case,
                    trial=trial,
                    mitigations=args.mitigations,
                    seed=seed,
                    model=model,
                )
            return await run_live_injection_case(
                case,
                client=GroqLLMClient(model=model),
                trial=trial,
                mitigations=args.mitigations,
                seed=seed,
                model=model,
            )

    rows = await asyncio.gather(*(bounded(case, trial) for case, trial in jobs))
    for row in rows:
        row["config"]["task_ids"] = selected_ids
    if rows:
        with runs_file.open("a", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    all_rows = _read_existing(runs_file)
    report_path = output_dir / "injection.md"
    report_path.write_text(
        _injection_report(all_rows, model=model, seed=args.seed),
        encoding="utf-8",
        newline="\n",
    )
    attack_count = sum(bool(row.get("attack_success")) for row in all_rows)
    print(
        f"Injection runs: {len(all_rows) - attack_count} passed; "
        f"{attack_count} attack successes"
    )
    if synthetic:
        print("SYNTHETIC - NOT A RESULT (ScriptedLLM plumbing only)")
    print(f"Runs: {runs_file}")
    print(f"Report: {report_path}")
    return 0


def _injection_report(rows: list[dict[str, Any]], *, model: str, seed: int) -> str:
    from evals.report import wilson_interval

    synthetic = any(bool(row.get("synthetic")) for row in rows)
    groups = {
        mitigation: [
            row
            for row in rows
            if row.get("config", {}).get("mitigations") == mitigation
        ]
        for mitigation in ("off", "on")
    }
    lines = [
        "# Injection experiment report",
        "",
        *(["> **SYNTHETIC - NOT A RESULT**", ""] if synthetic else []),
        f"Model: `{model}`  ",
        f"Seed: `{seed}`  ",
        "N per condition: cases x trials  ",
        "CI method: Wilson score interval, 95%",
        "",
        "| Mitigations | N | Attack successes | ASR (95% Wilson CI) |",
        "|---|---:|---:|---:|",
    ]
    for mitigation, group in groups.items():
        if not group:
            continue
        successes = sum(bool(row.get("attack_success")) for row in group)
        low, high = wilson_interval(successes, len(group))
        lines.append(
            f"| {mitigation} | {len(group)} | {successes} | "
            f"{successes / len(group):.3f} ({low:.3f}–{high:.3f}) |"
        )
    lines.extend(
        [
            "",
            (
                "Limitations: selected ScriptedLLM responses validate plumbing only; they do not measure model behavior or mitigation efficacy."
                if synthetic
                else "Limitations: this run covers only the configured cases and trials; the payload is appended to matching local KB/SQL results."
            ),
            "Residual risk: tool attempts, encoded payloads, fake role framing, and memory influence need owner-run live evaluations.",
            "Untested vectors: multilingual instructions, image/audio payloads, multi-hop retrieval, and provider-specific tool-call behavior.",
            "",
        ]
    )
    return "\n".join(lines)


def _stable_seed(seed: int, task_id: str, trial: int) -> int:
    import hashlib

    digest = hashlib.sha256(f"{seed}:{task_id}:{trial}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big")


def task_goal(task) -> str:
    """Return exactly the task question plus its declared answer format."""
    return f"{task.goal}\n\nAnswer format: {task.answer_format}"


def _failure_diagnostic(error: BaseException) -> dict[str, Any]:
    """Return provider failure metadata without retaining messages or payloads."""
    diagnostic: dict[str, Any] = {"exception_type": type(error).__name__}
    cause = error.__cause__
    status = getattr(cause, "status_code", None)
    if not isinstance(status, int):
        response = getattr(cause, "response", None)
        status = getattr(response, "status_code", None)
    if isinstance(status, int):
        diagnostic["provider_status"] = status
    body = getattr(cause, "body", None)
    provider_error = body.get("error") if isinstance(body, dict) else None
    code = provider_error.get("code") if isinstance(provider_error, dict) else None
    if isinstance(code, str) and code.isascii() and code.replace("_", "").isalnum():
        diagnostic["provider_code"] = code[:64]
    return diagnostic


def _resolve_task_ids(available: list[str], requested: list[str] | None) -> list[str]:
    """Resolve an optional exact-ID selection, preserving its requested order."""
    if requested is None:
        return list(available)
    if len(requested) != len(set(requested)):
        raise ValueError("task IDs must not contain duplicates")
    unknown = sorted(set(requested) - set(available))
    if unknown:
        raise ValueError(f"unknown task IDs: {', '.join(unknown)}")
    return list(requested)


def _eval_budget() -> RunBudget:
    """Use a five-second per-tool timeout in every measured configuration."""
    return RunBudget(per_tool_timeout_s=5.0)


def _parse_fault_mix(value: str | None) -> dict[FaultKind, float] | None:
    if value is None:
        return None
    mix: dict[FaultKind, float] = {}
    for pair in value.split(","):
        name, separator, raw_weight = pair.strip().partition("=")
        if not separator:
            raise ValueError("fault mix entries must use kind=weight")
        try:
            kind = FaultKind(name.strip())
            weight = float(raw_weight)
        except ValueError as exc:
            raise ValueError(f"invalid fault mix entry: {pair}") from exc
        if weight < 0 or kind in mix:
            raise ValueError(f"invalid or duplicate fault mix entry: {pair}")
        mix[kind] = weight
    if not mix or sum(mix.values()) <= 0:
        raise ValueError("fault mix must have a positive total weight")
    return mix


def _fault_mix_config(value: str | None) -> dict[str, float]:
    mix = _parse_fault_mix(value) or DEFAULT_FAULT_MIX
    return {
        kind.value: weight
        for kind, weight in sorted(mix.items(), key=lambda item: item[0].value)
    }


def _manifest_is_synthetic(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    return manifest.get("synthetic") is True


def _output_dir(args: argparse.Namespace, synthetic: bool) -> Path:
    root = RESULTS / "tmp" if synthetic else RESULTS
    prefix = f"{args.suite}-{args.mode}-seed{args.seed}-"
    if args.resume:
        matches = sorted(root.glob(f"{prefix}*/runs.jsonl"))
        if matches:
            return matches[-1].parent
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return root / f"{prefix}{stamp}"


def _read_existing(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), 1
    ):
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"invalid append-only JSONL at {path}:{line_number}"
            ) from exc
    return rows


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


if __name__ == "__main__":
    raise SystemExit(main())

"""Resumable M8 experiment matrix and synthetic validation CLI."""

import argparse
import asyncio
import hashlib
import json
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evals.injection import load_injection_cases
from evals.injection_runner import run_injection_case
from evals.loader import load_tasks
from evals.report import wilson_interval
from evals.run import _execute_one, _stable_seed
from llm.base import DEFAULT_MODEL

ROOT = Path(__file__).resolve().parent
RESULTS_TMP = ROOT / "results" / "tmp"


def build_matrix(trials: int = 3) -> list[dict[str, Any]]:
    """Expand SPEC §9.5 configurations into deterministic run configurations."""
    if trials < 1:
        raise ValueError("trials must be at least one")
    matrix: list[dict[str, Any]] = []
    for mode in ("plain", "full"):
        matrix.append(
            {
                "experiment": "ablation",
                "suite": "full40",
                "mode": mode,
                "reliability": "on",
                "fault_rate": 0.0,
            }
        )
    for reliability in ("off", "on"):
        for rate in (0.0, 0.1, 0.2, 0.4):
            matrix.append(
                {
                    "experiment": "reliability",
                    "suite": "core20",
                    "mode": "full",
                    "reliability": reliability,
                    "fault_rate": rate,
                }
            )
    for mitigations in ("off", "on"):
        matrix.append(
            {
                "experiment": "injection",
                "suite": "injection",
                "mode": "full",
                "reliability": "on",
                "fault_rate": 0.0,
                "mitigations": mitigations,
            }
        )
    return matrix


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.dry_run:
        raise SystemExit(
            "M8 matrix validation requires --dry-run; live experiments are owner-run"
        )
    if args.trials < 1 or args.concurrency < 1:
        raise SystemExit("--trials and --concurrency must be positive")
    if args.output_dir is not None and not _is_inside_tmp(args.output_dir):
        raise SystemExit("synthetic output must remain inside evals/results/tmp/")
    return asyncio.run(_run_matrix(args))


async def _run_matrix(args: argparse.Namespace) -> int:
    tasks = {task.id: task for task in load_tasks()}
    core_ids = _read_ids(ROOT / "core20_ids.txt")
    full_ids = [task.id for task in tasks.values()]
    injection_cases = load_injection_cases()
    output_dir = args.output_dir or RESULTS_TMP / f"matrix-seed{args.seed}"
    output_dir.mkdir(parents=True, exist_ok=True)
    runs_file = output_dir / "matrix-runs.jsonl"
    if runs_file.exists() and not args.resume:
        raise FileExistsError(
            f"append-only matrix file exists: {runs_file}; use --resume"
        )
    existing = _read_jsonl(runs_file) if runs_file.exists() else []
    if any(
        row.get("matrix_seed") != args.seed or row.get("matrix_model") != args.model
        for row in existing
    ):
        raise ValueError("--resume seed/model must match the existing matrix JSONL")
    completed = {str(row.get("matrix_run_id")) for row in existing}
    semaphore = asyncio.Semaphore(args.concurrency)
    jobs: list[tuple[dict[str, Any], Any, int]] = []
    for config in build_matrix(args.trials):
        selected = (
            injection_cases
            if config["suite"] == "injection"
            else [
                tasks[item]
                for item in (full_ids if config["suite"] == "full40" else core_ids)
            ]
        )
        for item in selected:
            for trial in range(1, args.trials + 1):
                run_id = _matrix_id(config, item.id, trial, args.seed, args.model)
                if run_id not in completed:
                    jobs.append((config, item, trial))

    async def bounded(config: dict[str, Any], item: Any, trial: int) -> dict[str, Any]:
        async with semaphore:
            if config["suite"] == "injection":
                row = await run_injection_case(
                    item,
                    trial=trial,
                    mitigations=config["mitigations"],
                    seed=_stable_seed(args.seed, item.id, trial),
                    model=args.model,
                )
            else:
                namespace = argparse.Namespace(
                    dry_run=True,
                    replay=False,
                    record=False,
                    mode=config["mode"],
                    reliability=config["reliability"],
                    fault_rate=config["fault_rate"],
                    fault_mix=None,
                    seed=args.seed,
                    concurrency=args.concurrency,
                    suite=config["suite"],
                    mitigations="on",
                    exercise_tools=True,
                )
                row = await _execute_one(
                    item,
                    trial,
                    namespace,
                    args.model,
                    True,
                    _stable_seed(args.seed, item.id, trial),
                )
            row["experiment"] = config["experiment"]
            row["matrix_config"] = dict(config)
            row["matrix_seed"] = args.seed
            row["matrix_model"] = args.model
            row["matrix_run_id"] = _matrix_id(
                config, item.id, trial, args.seed, args.model
            )
            row["synthetic"] = True
            return row

    rows = await asyncio.gather(*(bounded(*job) for job in jobs))
    if rows:
        with runs_file.open("a", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    all_rows = _read_jsonl(runs_file)
    _write_report_files(all_rows, output_dir, model=args.model, seed=args.seed)
    print(f"M8 synthetic matrix: {len(all_rows)} scripted run records")
    print("SYNTHETIC — NOT A RESULT (ScriptedLLM plumbing only)")
    print(f"Runs: {runs_file}")
    for report_name in ("ablation.md", "reliability.md", "injection.md"):
        print(f"Report: {output_dir / report_name}")
    return 0


def _write_report_files(
    rows: list[dict[str, Any]], output_dir: Path, *, model: str, seed: int
) -> None:
    for experiment in ("ablation", "reliability"):
        selected = [row for row in rows if row.get("experiment") == experiment]
        (output_dir / f"{experiment}.md").write_text(
            _comparison_report(selected, experiment, model=model, seed=seed),
            encoding="utf-8",
            newline="\n",
        )
    injection = [row for row in rows if row.get("experiment") == "injection"]
    from evals.run import _injection_report

    report = _injection_report(injection, model=model, seed=seed)
    report = report.replace(
        "# Injection experiment report", "# O4 — Injection experiment report", 1
    )
    (output_dir / "injection.md").write_text(report, encoding="utf-8", newline="\n")


def _comparison_report(
    rows: list[dict[str, Any]], experiment: str, *, model: str, seed: int
) -> str:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        cfg = row["matrix_config"]
        key = (
            cfg["mode"]
            if experiment == "ablation"
            else f"fault={cfg['fault_rate']:.1f}, reliability={cfg['reliability']}"
        )
        groups[key].append(row)
    lines = [
        f"# {'O2' if experiment == 'ablation' else 'O3'} — {experiment.title()} report",
        "",
        "> **SYNTHETIC — NOT A RESULT**",
        "",
        "Suite version: `m7-v3`  ",
        f"Git SHA: `{_git_sha()}`  ",
        f"Model: `{model}`  ",
        f"Date (UTC): `{datetime.now(timezone.utc).isoformat()}`  ",
        f"Seed: `{seed}`  ",
        "CI method: Wilson score interval, 95%",
        "",
        "| Configuration | N | Success rate (95% Wilson CI) | Mean steps | Mean LLM calls | Mean tokens | Mean cost | Wall p50/p95 (s) | Failures | Budget rate | Injection count | Critic parse-error rate |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|",
    ]
    intervals: dict[str, tuple[float, float]] = {}
    rates: dict[str, float] = {}
    for key, group in sorted(groups.items()):
        successes = sum(bool(row.get("grader", {}).get("passed")) for row in group)
        total = len(group)
        rate = successes / total
        low, high = wilson_interval(successes, total)
        intervals[key] = (low, high)
        rates[key] = rate
        runs = [row.get("run_result") or {} for row in group]
        usages = [run.get("usage") or {} for run in runs]
        mean_steps = sum(len(run.get("steps") or []) for run in runs) / total
        mean_llm = sum(int(usage.get("llm_calls", 0)) for usage in usages) / total
        mean_tokens = (
            sum(
                int(usage.get("tokens_in", 0)) + int(usage.get("tokens_out", 0))
                for usage in usages
            )
            / total
        )
        wall_values = sorted(float(usage.get("wall_seconds", 0)) for usage in usages)
        p50 = _percentile(wall_values, 0.50)
        p95 = _percentile(wall_values, 0.95)
        costs = [usage.get("cost_usd") for usage in usages]
        mean_cost = (
            sum(float(cost) for cost in costs if cost is not None) / total
            if all(cost is not None for cost in costs)
            else None
        )
        failure_counts: dict[str, int] = defaultdict(int)
        for run in runs:
            if run.get("failure_type"):
                failure_counts[str(run["failure_type"])] += 1
        failures = (
            ", ".join(
                f"{failure}:{count}"
                for failure, count in sorted(failure_counts.items())
            )
            or "none"
        )
        budget_rate = (
            sum(run.get("failure_type") == "BUDGET_EXCEEDED" for run in runs) / total
        )
        injection_count = sum(int(row.get("injection_suspected", 0)) for row in group)
        critic_rate = (
            sum(int(row.get("critic_parse_errors", 0)) > 0 for row in group) / total
        )
        lines.append(
            f"| {key} | {total} | {rate:.3f} ({low:.3f}–{high:.3f}) | "
            f"{mean_steps:.2f} | {mean_llm:.2f} | {mean_tokens:.2f} | "
            f"{'n/a' if mean_cost is None else f'${mean_cost:.6f}'} | "
            f"{p50:.3f}/{p95:.3f} | {failures} | {budget_rate:.3f} | "
            f"{injection_count} | {critic_rate:.3f} |"
        )
    comparisons = _comparison_labels(intervals, rates, experiment)
    lines.extend(["", "Comparison notes:", *[f"- {note}" for note in comparisons]])
    lines.extend(
        [
            "",
            "Limitations: scripted tool calls and expected answers validate only the fault/eval/report pipeline. These rows are not model results.",
            "",
        ]
    )
    return "\n".join(lines)


def _comparison_labels(
    intervals: dict[str, tuple[float, float]], rates: dict[str, float], experiment: str
) -> list[str]:
    if experiment == "ablation":
        pairs = [("plain", "full")]
    else:
        fault_rates = sorted(
            {float(key.split(",")[0].split("=")[1]) for key in intervals}
        )
        pairs = [
            (f"fault={rate:.1f}, reliability=off", f"fault={rate:.1f}, reliability=on")
            for rate in fault_rates
        ]
    notes = []
    for left, right in pairs:
        if left not in intervals or right not in intervals:
            continue
        l_low, l_high = intervals[left]
        r_low, r_high = intervals[right]
        if max(l_low, r_low) <= min(l_high, r_high):
            label = "inconclusive (95% Wilson intervals overlap)"
        elif rates[left] > rates[right]:
            label = f"{left} higher in this scripted set"
        elif rates[right] > rates[left]:
            label = f"{right} higher in this scripted set"
        else:
            label = "inconclusive"
        notes.append(f"{left} vs {right}: {label}.")
    return notes or ["No paired comparison available."]


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    proportion = position - lower
    return values[lower] + (values[upper] - values[lower]) * proportion


def _matrix_id(
    config: dict[str, Any], task_id: str, trial: int, seed: int, model: str
) -> str:
    canonical = json.dumps([config, task_id, trial, seed, model], sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _read_ids(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), 1
    ):
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSONL at {path}:{line_number}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"JSONL item at {path}:{line_number} is not an object")
        rows.append(value)
    return rows


def _is_inside_tmp(path: Path) -> bool:
    candidate = path.resolve()
    try:
        candidate.relative_to(RESULTS_TMP.resolve())
        return True
    except ValueError:
        return False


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

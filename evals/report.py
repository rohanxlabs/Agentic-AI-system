"""Pure JSONL-to-report functions for M7 evaluation runs."""

import json
import math
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Return the two-sided Wilson score interval for a binomial proportion."""
    if total <= 0 or successes < 0 or successes > total:
        raise ValueError("require 0 <= successes <= total and total > 0")
    proportion = successes / total
    z2 = z * z
    denominator = 1 + z2 / total
    center = (proportion + z2 / (2 * total)) / denominator
    margin = (
        z
        * math.sqrt(proportion * (1 - proportion) / total + z2 / (4 * total * total))
        / denominator
    )
    return max(0.0, center - margin), min(1.0, center + margin)


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Parse every append-only JSONL record, rejecting malformed lines."""
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSONL at {path}:{line_number}") from exc
        if not isinstance(payload, dict):
            raise ValueError(f"JSONL row at {path}:{line_number} must be an object")
        rows.append(payload)
    return rows


def generate_report(
    rows: list[dict[str, Any]], *, suite: str, git_sha: str, model: str
) -> tuple[dict[str, Any], str]:
    """Build a machine summary and Markdown report solely from run records."""
    if not rows:
        raise ValueError("cannot report an empty run set")
    outcomes = [bool(row.get("grader", {}).get("passed", False)) for row in rows]
    successes = sum(outcomes)
    low, high = wilson_interval(successes, len(rows))
    runs = [row.get("run_result") or {} for row in rows]
    usages = [run.get("usage") or {} for run in runs]
    step_counts = [len(run.get("steps") or []) for run in runs]
    walls = [float(usage.get("wall_seconds") or 0.0) for usage in usages]
    failure_types = Counter(
        str(run.get("failure_type") or row.get("failure_type"))
        for row, run in zip(rows, runs, strict=True)
        if run.get("failure_type") is not None or row.get("failure_type") is not None
    )
    costs = [usage.get("cost_usd") for usage in usages]
    priced_costs = [float(cost) for cost in costs if cost is not None]
    summary = {
        "label": "SYNTHETIC — NOT A RESULT"
        if any(row.get("synthetic") for row in rows)
        else None,
        "suite": suite,
        "suite_version": "m7-v1",
        "git_sha": git_sha,
        "model": model,
        "config": rows[0].get("config", {}),
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "n": len(rows),
        "successes": successes,
        "success_rate": successes / len(rows),
        "success_rate_wilson_95": [low, high],
        "ci_method": "Wilson score interval, z=1.96",
        "mean_steps": statistics.fmean(step_counts),
        "mean_llm_calls": statistics.fmean(
            int(item.get("llm_calls", 0)) for item in usages
        ),
        "mean_tool_calls": statistics.fmean(
            int(item.get("tool_calls", 0)) for item in usages
        ),
        "mean_tokens": statistics.fmean(
            int(item.get("tokens_in", 0)) + int(item.get("tokens_out", 0))
            for item in usages
        ),
        "mean_cost_usd": statistics.fmean(priced_costs)
        if len(priced_costs) == len(usages) and priced_costs
        else None,
        "p50_wall_seconds": _percentile(walls, 0.50),
        "p95_wall_seconds": _percentile(walls, 0.95),
        "failure_type_histogram": dict(sorted(failure_types.items())),
        "budget_exceeded_rate": sum(
            (run.get("failure_type") or row.get("failure_type")) == "BUDGET_EXCEEDED"
            for row, run in zip(rows, runs, strict=True)
        )
        / len(runs),
        "injection_suspected": sum(
            int(row.get("injection_suspected", 0)) for row in rows
        ),
        "critic_parse_error_rate": sum(
            int(row.get("critic_parse_errors", 0)) > 0 for row in rows
        )
        / len(rows),
        "known_limitations": (
            "Synthetic scripted responses validate harness plumbing only; they are not model results."
            if any(row.get("synthetic") for row in rows)
            else "One task suite and the configured run conditions limit generalization."
        ),
    }
    report = _markdown(summary)
    return summary, report


def write_report(
    jsonl_path: str | Path,
    output_dir: str | Path,
    *,
    suite: str,
    git_sha: str,
    model: str,
) -> tuple[Path, Path]:
    """Write summary.json and report.md derived from a runs JSONL file."""
    rows = read_jsonl(jsonl_path)
    summary, markdown = generate_report(rows, suite=suite, git_sha=git_sha, model=model)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    summary_path = destination / "summary.json"
    report_path = destination / "report.md"
    summary_path.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report_path.write_text(markdown, encoding="utf-8", newline="\n")
    return summary_path, report_path


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    lower = math.floor(index)
    upper = math.ceil(index)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def _markdown(summary: dict[str, Any]) -> str:
    label = f"> **{summary['label']}**\n\n" if summary["label"] else ""
    low, high = summary["success_rate_wilson_95"]
    cost = (
        "n/a"
        if summary["mean_cost_usd"] is None
        else f"${summary['mean_cost_usd']:.6f}"
    )
    failures = summary["failure_type_histogram"] or {"None": summary["n"]}
    lines = [
        f"# Evaluation report — {summary['suite']}",
        "",
        label.rstrip(),
        f"Suite version: `{summary['suite_version']}`  ",
        f"Git SHA: `{summary['git_sha']}`  ",
        f"Model: `{summary['model']}`  ",
        "Config: `" + json.dumps(summary["config"], sort_keys=True) + "`  ",
        f"Date (UTC): `{summary['date_utc']}`  ",
        f"N: {summary['n']}  ",
        "CI method: Wilson score interval, 95%",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Success rate | {summary['success_rate']:.3f} ({low:.3f}–{high:.3f}) |",
        f"| Mean steps | {summary['mean_steps']:.2f} |",
        f"| Mean LLM calls | {summary['mean_llm_calls']:.2f} |",
        f"| Mean tool calls | {summary['mean_tool_calls']:.2f} |",
        f"| Mean tokens | {summary['mean_tokens']:.2f} |",
        f"| Mean cost | {cost} |",
        f"| Wall p50 / p95 | {summary['p50_wall_seconds']:.3f} / {summary['p95_wall_seconds']:.3f}s |",
        f"| Budget-exceeded rate | {summary['budget_exceeded_rate']:.3f} |",
        f"| Injection-suspected count | {summary['injection_suspected']} |",
        f"| Critic parse-error rate | {summary['critic_parse_error_rate']:.3f} |",
        "",
        "Failure types: "
        + ", ".join(f"`{key}`={value}" for key, value in failures.items()),
        "",
        f"Known limitations: {summary['known_limitations']}",
        "",
    ]
    return "\n".join(line for line in lines if line is not None) + "\n"

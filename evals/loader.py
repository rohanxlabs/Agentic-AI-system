"""Load the repository's JSON-compatible YAML task files without dependencies."""

import json
from pathlib import Path

from evals.models import EvalTask

TASKS_DIR = Path(__file__).resolve().parent / "tasks"


def load_tasks(directory: str | Path = TASKS_DIR) -> list[EvalTask]:
    """Read tasks in lexical order and reject duplicate identifiers."""
    root = Path(directory)
    tasks: list[EvalTask] = []
    seen: set[str] = set()
    for path in sorted(root.glob("*.yaml")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid JSON-compatible YAML in {path.name}") from exc
        task = EvalTask.model_validate(payload)
        if task.id in seen:
            raise ValueError(f"duplicate task id: {task.id}")
        seen.add(task.id)
        tasks.append(task)
    return tasks

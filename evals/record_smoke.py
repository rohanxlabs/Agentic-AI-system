"""Record offline smoke cassettes through ScriptedLLM and CassetteLLM(record)."""

import json
from pathlib import Path

from agents.manager import AgentManager
from evals.loader import load_tasks
from evals.selection import ids_from_file
from evals.synthetic import scripted_llm
from evals.run import task_goal
from llm.base import DEFAULT_MODEL
from llm.cassette import CassetteLLM

CASSETTE_DIR = Path(__file__).resolve().parent / "cassettes"


async def record_smoke() -> int:
    """Create the ten committed, synthetic-only offline smoke recordings."""
    selected = set(ids_from_file("smoke_ids.txt"))
    tasks = [task for task in load_tasks() if task.id in selected]
    if len(tasks) != 10 or {task.id for task in tasks} != selected:
        raise ValueError("smoke task ID list must resolve to exactly ten tasks")
    for task in tasks:
        client = CassetteLLM(
            scripted_llm(task),
            cassette_dir=CASSETTE_DIR,
            mode="record",
            model=DEFAULT_MODEL,
            temperature=0.3,
        )
        await AgentManager(client, mode="full", reliability=False).run(
            task_goal(task), allowed_tools=[str(name) for name in task.allowed_tools]
        )
    manifest = {
        "model": DEFAULT_MODEL,
        "temperature": 0.3,
        "synthetic": True,
        "expected_smoke_failures": ["t3-unanswerable-warranty-model"],
        "label": "SYNTHETIC — NOT A RESULT",
        "purpose": "Offline eval harness plumbing only; generated via ScriptedLLM and CassetteLLM record mode.",
    }
    (CASSETTE_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Recorded 10 SYNTHETIC smoke tasks in {CASSETTE_DIR}")
    return 10


if __name__ == "__main__":
    import asyncio

    asyncio.run(record_smoke())

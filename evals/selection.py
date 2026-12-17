"""Fixed M7 task selections for smoke replay and the seed-7 core20 sample."""

import random
from pathlib import Path

from evals.models import EvalTask

ROOT = Path(__file__).resolve().parent


def ids_from_file(name: str) -> list[str]:
    return [
        line.strip()
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def core20_sample(tasks: list[EvalTask], seed: int = 7) -> list[str]:
    """Choose 7/7/6 tasks stratified over tiers with a fixed seed."""
    rng = random.Random(seed)
    result: list[str] = []
    for tier, count in ((1, 7), (2, 7), (3, 6)):
        candidates = sorted(task.id for task in tasks if task.tier == tier)
        result.extend(sorted(rng.sample(candidates, count)))
    return result

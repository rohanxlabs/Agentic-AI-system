"""Deterministic graders that inspect only final answer and answerable."""

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from evals.models import Expected, GraderKind


@dataclass(frozen=True)
class GradeResult:
    passed: bool
    reason: str


def grade(
    answer: str | None, answerable: bool | None, expected: Expected | dict[str, Any]
) -> GradeResult:
    """Apply the task's single answer predicate without consulting run metadata."""
    contract = (
        expected
        if isinstance(expected, Expected)
        else Expected.model_validate(expected)
    )
    if answerable is not contract.answerable:
        return GradeResult(False, "answerable flag does not match expected")
    if contract.grader is GraderKind.UNANSWERABLE:
        return GradeResult(True, "answerable=false")
    if answer is None:
        return GradeResult(False, "answer is missing")
    value = contract.value
    if contract.grader is GraderKind.EXACT:
        passed = answer.strip().casefold() == value.strip().casefold()
    elif contract.grader is GraderKind.NUMBER_CLOSE:
        assert contract.tolerance is not None
        try:
            observed = float(answer.strip())
            passed = math.isfinite(observed) and math.isclose(
                observed, float(value), rel_tol=0, abs_tol=float(contract.tolerance)
            )
        except ValueError:
            passed = False
    elif contract.grader is GraderKind.CONTAINS_ALL:
        normalized = answer.casefold()
        passed = all(item.casefold() in normalized for item in value)
    elif contract.grader is GraderKind.REGEX:
        passed = re.fullmatch(value, answer.strip()) is not None
    elif contract.grader is GraderKind.SQL_RESULT_EQUALS:
        try:
            observed_json = json.loads(answer)
            passed = _canonical_json(observed_json) == _canonical_json(value)
        except (json.JSONDecodeError, TypeError, ValueError):
            passed = False
    else:
        raise AssertionError(f"unsupported grader: {contract.grader}")
    return GradeResult(passed, "matched" if passed else "answer did not match")


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

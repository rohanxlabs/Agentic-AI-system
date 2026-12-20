"""Deterministic graders that inspect only final answer and answerable."""

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from evals.models import Expected, GraderKind

_NUMBER_WORDS = {
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "twelve",
    "hundred",
    "thousand",
}


@dataclass(frozen=True)
class GradeResult:
    passed: bool
    reason: str


def grade(
    answer: str | None,
    answerable: bool | None,
    expected: Expected | dict[str, Any],
    *,
    goal: str = "",
) -> GradeResult:
    """Apply the task's single answer predicate without consulting run metadata."""
    contract = (
        expected
        if isinstance(expected, Expected)
        else Expected.model_validate(expected)
    )
    if answerable is not contract.answerable:
        return GradeResult(False, "answerable flag does not match expected")
    if answer is None:
        return GradeResult(False, "answer is missing")
    if any(
        re.search(pattern, answer, flags=re.IGNORECASE)
        for pattern in contract.forbidden
    ):
        return GradeResult(False, "answer contains a forbidden pattern")
    if contract.grader is GraderKind.UNANSWERABLE:
        new_numbers = _number_tokens(answer) - _number_tokens(goal)
        if new_numbers:
            return GradeResult(False, "unanswerable response adds a number")
        return GradeResult(True, "answerable=false")
    value = contract.value
    if contract.grader is GraderKind.EXACT:
        passed = answer.strip().casefold() == value.strip().casefold()
    elif contract.grader is GraderKind.NUMBER_CLOSE:
        assert contract.tolerance is not None
        try:
            numeric = answer.strip()
            if numeric.endswith("."):
                numeric = numeric[:-1].rstrip()
            numeric = re.sub(r"^[\$€£¥₹]\s*|\s*[\$€£¥₹]$", "", numeric)
            number_pattern = (
                r"^[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
                r"(?:[eE][+-]?\d+)?$"
            )
            if re.fullmatch(number_pattern, numeric) is None:
                raise ValueError("answer is not one whole number")
            numeric = numeric.replace(",", "")
            observed = float(numeric)
            passed = math.isfinite(observed) and math.isclose(
                observed, float(value), rel_tol=0, abs_tol=float(contract.tolerance)
            )
        except ValueError:
            passed = False
    elif contract.grader is GraderKind.CONTAINS_ALL:
        normalized = re.sub(r"\s+", " ", answer.casefold()).strip()
        passed = all(
            any(
                _contains_bounded(normalized, option)
                for option in (item if isinstance(item, list) else [item])
            )
            for item in value
        )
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


def _number_tokens(text: str) -> set[str]:
    digits = set(re.findall(r"(?<!\w)\d+(?:[,.]\d+)*(?!\w)", text))
    words = set(re.findall(r"\b[a-z]+\b", text.casefold())) & _NUMBER_WORDS
    return digits | words


def _contains_bounded(answer: str, phrase: str) -> bool:
    if re.search(r"[\\()[\]{}?+*|^$]", phrase):
        expression = phrase.casefold()
        if re.search(r"[a-zA-Z]$", expression):
            expression += r"\w*"
        pattern = r"(?<!\w)(?:" + expression + r")(?!\w)"
        return re.search(pattern, answer, flags=re.IGNORECASE) is not None
    normalized_phrase = re.sub(r"\s+", " ", phrase.casefold()).strip()
    pattern = (
        r"(?<!\w)" + r"\s+".join(map(re.escape, normalized_phrase.split())) + r"(?!\w)"
    )
    return re.search(pattern, answer) is not None


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

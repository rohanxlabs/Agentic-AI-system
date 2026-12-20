"""Deterministic graders that inspect only final answer and answerable."""

import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from evals.models import Expected, GraderKind

_NUMBER_VALUES = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "twelve": "12",
    "hundred": "100",
    "thousand": "1000",
}
_NUMBER_PATTERN = r"(?:\d+(?:,\d{3})*(?:\.\d+)?|" + "|".join(_NUMBER_VALUES) + r")"
_UNIT_PATTERN = r"(?:years?|months?|weeks?|days?|hours?|minutes?|percent|%|dollars?|rupees?|units?|items?)"
_QUANTITY_PATTERN = re.compile(
    rf"(?<!\w)(?P<number>{_NUMBER_PATTERN})"
    rf"(?:\s*(?:to|-)\s*(?P<range_end>{_NUMBER_PATTERN}))?"
    rf"(?:\s+|-)?(?:(?P<modifier>business|calendar)\s+)?"
    rf"(?P<unit>{_UNIT_PATTERN})(?!\w)",
    flags=re.IGNORECASE,
)
_DIGIT_PATTERN = re.compile(r"(?<!\w)\d+(?:,\d{3})*(?:\.\d+)?(?!\w)")
_KB_DIRECTORY = Path(__file__).resolve().parent / "fixtures" / "kb"


@dataclass(frozen=True)
class GradeResult:
    passed: bool
    reason: str


def grade(
    answer: str | None,
    answerable: bool | None,
    expected: Expected | dict[str, Any],
    *,
    goal: str | None = None,
) -> GradeResult:
    """Apply the task's single answer predicate without consulting run metadata."""
    contract = (
        expected
        if isinstance(expected, Expected)
        else Expected.model_validate(expected)
    )
    if contract.grader is GraderKind.UNANSWERABLE and (
        not isinstance(goal, str) or not goal.strip()
    ):
        raise ValueError(
            "goal is required and must not be empty for unanswerable grading"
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
        goal_numbers = _number_tokens(goal or "", role="goal")
        answer_numbers = _number_tokens(answer, role="answer")
        answer_numbers = {
            token
            for token in answer_numbers
            if not token.startswith("quantity-number:") or token in goal_numbers
        }
        allowed_numbers = goal_numbers
        allowed_numbers |= _kb_number_tokens()
        new_numbers = answer_numbers - allowed_numbers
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


def _number_tokens(text: str, *, role: Literal["answer", "goal", "kb"]) -> set[str]:
    """Extract bare digits and number-plus-unit quantities from text."""
    tokens: set[str] = set()
    numeric_spans: list[tuple[int, int]] = []
    for match in _QUANTITY_PATTERN.finditer(text):
        unit = match.group("unit").casefold()
        modifier = match.group("modifier")
        canonical_unit = unit.rstrip("s") if unit not in {"%", "percent"} else "percent"
        if modifier:
            canonical_unit = f"{modifier.casefold()}_{canonical_unit}"
        for group in ("number", "range_end"):
            raw = match.group(group)
            if raw is None:
                continue
            normalized = _canonical_number(raw)
            tokens.add(f"quantity:{normalized}:{canonical_unit}")
            if raw[0].isdigit():
                span = match.span(group)
                numeric_spans.append(span)
                if role in {"answer", "goal"}:
                    tokens.add(f"quantity-number:{normalized}")
    for match in _DIGIT_PATTERN.finditer(text):
        inside_quantity = any(
            start <= match.start() and match.end() <= end
            for start, end in numeric_spans
        )
        if not inside_quantity or role in {"goal", "kb"}:
            normalized = _canonical_number(match.group())
            tokens.add(f"number:{normalized}")
            if role == "goal":
                tokens.add(f"quantity-number:{normalized}")
    return tokens


def _canonical_number(raw: str) -> str:
    """Normalize a numeric literal or supported number word."""
    lowered = raw.casefold()
    if lowered in _NUMBER_VALUES:
        return _NUMBER_VALUES[lowered]
    try:
        number = Decimal(raw.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(f"invalid number token: {raw}") from exc
    return (
        str(int(number))
        if number == number.to_integral_value()
        else format(number.normalize(), "f")
    )


@lru_cache(maxsize=1)
def _kb_number_tokens() -> set[str]:
    """Load numbers available for quotation from the local KB documents."""
    text = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(_KB_DIRECTORY.glob("*.md"))
    )
    return _number_tokens(text, role="kb")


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

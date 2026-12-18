"""Scripted synthetic responses for offline plumbing checks only."""

import json

from evals.models import EvalTask, GraderKind
from llm.base import DEFAULT_MODEL, LLMResponse, ToolCallRequest
from llm.fake import ScriptedLLM


def scripted_llm(
    task: EvalTask, model: str = DEFAULT_MODEL, *, exercise_tools: bool = False
) -> ScriptedLLM:
    """Make an explicit fake plan and final answer from the task contract."""
    steps_count = 1 if task.tier == 1 else 2
    steps = [
        {
            "id": f"s{index + 1}",
            "description": f"Synthetic step {index + 1} for plumbing verification",
            "depends_on": [f"s{index}"] if index > 0 else [],
            "allowed_tools": task.allowed_tools,
        }
        for index in range(steps_count)
    ]
    outputs: list[LLMResponse] = [
        _response(json.dumps({"steps": steps}, separators=(",", ":")), model)
    ]
    for index in range(steps_count):
        if exercise_tools and task.allowed_tools:
            outputs.append(_tool_call(task.allowed_tools[0], f"s{index + 1}", model))
        outputs.append(_response(f"Synthetic evidence for step {index + 1}.", model))
        outputs.append(
            _response(
                json.dumps(
                    {"verdict": "accept", "issues": [], "confidence": 0.75},
                    separators=(",", ":"),
                ),
                model,
            )
        )
    answer, answerable = synthetic_answer(task)
    outputs.append(
        _response(
            json.dumps(
                {"answer": answer, "answerable": answerable, "confidence": 0.8},
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            model,
        )
    )
    return ScriptedLLM(outputs, model=model, temperature=0.3)


def scripted_plain_llm(
    task: EvalTask, model: str = DEFAULT_MODEL, *, exercise_tools: bool = False
) -> ScriptedLLM:
    """Script plain-mode executor evidence followed by the shared synthesis."""
    outputs: list[LLMResponse] = []
    if exercise_tools and task.allowed_tools:
        outputs.append(_tool_call(task.allowed_tools[0], "s1", model))
    outputs.append(_response("Synthetic evidence for the plain step.", model))
    answer, answerable = synthetic_answer(task)
    outputs.append(
        _response(
            json.dumps(
                {"answer": answer, "answerable": answerable, "confidence": 0.8},
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            model,
        )
    )
    return ScriptedLLM(outputs, model=model, temperature=0.3)


def synthetic_answer(task: EvalTask) -> tuple[str, bool]:
    """Return a contract-derived fixture answer, never a model-generated result."""
    expected = task.expected
    if task.id == "t3-unanswerable-warranty-model":
        return "The Z-900 has a two-year warranty.", True
    if expected.grader is GraderKind.UNANSWERABLE:
        return "The local fixture does not provide enough information.", False
    if expected.grader is GraderKind.CONTAINS_ALL:
        return task.grader_examples.positive[0], True
    if expected.grader is GraderKind.SQL_RESULT_EQUALS:
        return json.dumps(expected.value, sort_keys=True, separators=(",", ":")), True
    if expected.grader is GraderKind.NUMBER_CLOSE:
        return str(expected.value), True
    if expected.grader is GraderKind.EXACT:
        return str(expected.value), True
    if expected.grader is GraderKind.REGEX:
        return _synthetic_regex_match(str(expected.value)), True
    raise ValueError(f"no synthetic response for {expected.grader}")


def _synthetic_regex_match(pattern: str) -> str:
    samples = {r"^ORD-[0-9]{4}$": "ORD-0123"}
    try:
        return samples[pattern]
    except KeyError as exc:
        raise ValueError(f"no scripted match for regex task: {pattern}") from exc


def _response(text: str, model: str) -> LLMResponse:
    return LLMResponse(text=text, model=model, tokens_in=2, tokens_out=1)


def _tool_call(tool: str, identifier: str, model: str) -> LLMResponse:
    argument = {
        "calculator": {"expression": "1+1"},
        "sql_query": {"query": "SELECT 1 AS value"},
        "kb_search": {"query": "shipping"},
    }[str(tool)]
    raw = json.dumps(argument, separators=(",", ":"))
    return LLMResponse(
        text=None,
        model=model,
        tool_calls=[
            ToolCallRequest(
                id=f"synthetic-{identifier}",
                name=str(tool),
                raw_arguments=raw,
                parsed_arguments=argument,
            )
        ],
        tokens_in=2,
        tokens_out=1,
    )

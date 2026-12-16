"""Bounded AST arithmetic evaluator returning structured tool results."""

import ast
import math
import time
from typing import Any

from tools.result import ToolErrorType, ToolResult

MAX_EXPRESSION_CHARS = 200
MAX_EXPONENT = 1000


def calculate(expression: Any) -> ToolResult:
    """Evaluate arithmetic without names, calls, attributes, or unbounded powers."""
    started = time.monotonic()
    if not isinstance(expression, str):
        return _error(
            ToolErrorType.INVALID_ARGS, "expression must be a string", started
        )
    if not expression.strip():
        return _error(ToolErrorType.INVALID_ARGS, "expression cannot be empty", started)
    if len(expression) > MAX_EXPRESSION_CHARS:
        return _error(
            ToolErrorType.INVALID_ARGS,
            f"expression exceeds {MAX_EXPRESSION_CHARS} characters",
            started,
        )
    try:
        tree = ast.parse(expression, mode="eval")
        result = _SafeEvaluator().visit(tree.body)
    except ZeroDivisionError as exc:
        return _error(ToolErrorType.NON_FINITE, str(exc), started)
    except (SyntaxError, ValueError, TypeError, OverflowError) as exc:
        return _error(ToolErrorType.INVALID_ARGS, str(exc), started)
    if not math.isfinite(result):
        return _error(ToolErrorType.NON_FINITE, "result is not finite", started)
    content = str(int(result)) if result.is_integer() else str(result)
    return ToolResult(ok=True, content=content, latency_ms=_latency(started))


class _SafeEvaluator(ast.NodeVisitor):
    def visit_Constant(self, node: ast.Constant) -> float:
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("only numeric constants are allowed")
        return float(node.value)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> float:
        value = self.visit(node.operand)
        if isinstance(node.op, ast.USub):
            return -value
        raise ValueError("unsupported unary operator")

    def visit_BinOp(self, node: ast.BinOp) -> float:
        left, right = self.visit(node.left), self.visit(node.right)
        if isinstance(node.op, ast.Add):
            value = left + right
        elif isinstance(node.op, ast.Sub):
            value = left - right
        elif isinstance(node.op, ast.Mult):
            value = left * right
        elif isinstance(node.op, ast.Div):
            if right == 0:
                raise ZeroDivisionError("division by zero")
            value = left / right
        elif isinstance(node.op, ast.Pow):
            if abs(right) > MAX_EXPONENT:
                raise ValueError("exponent magnitude exceeds limit")
            value = left**right
        else:
            raise ValueError("unsupported binary operator")
        if not math.isfinite(value):
            raise _NonFiniteError("result is not finite")
        return value

    def generic_visit(self, node: ast.AST) -> Any:
        raise ValueError(f"unsupported expression: {type(node).__name__}")


class _NonFiniteError(ValueError):
    pass


def _error(error_type: ToolErrorType, message: str, started: float) -> ToolResult:
    if "not finite" in message or "exponent magnitude" in message:
        error_type = ToolErrorType.NON_FINITE
    return ToolResult(
        ok=False,
        error_type=error_type,
        error_message=message[:500],
        latency_ms=_latency(started),
    )


def _latency(started: float) -> float:
    return (time.monotonic() - started) * 1000

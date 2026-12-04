"""AST helpers shared by static rules."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Literal

AssertionKind = Literal["constant", "self_compare", "not_none", "other"]


@dataclass(frozen=True)
class AssertionInfo:
    line: int
    kind: AssertionKind


def dotted_name(node: ast.expr) -> str:
    """`pytest.mark.skip` -> "pytest.mark.skip"; unknown shapes -> ""."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return ""


def _is_truthy_constant(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and bool(node.value)


def _classify_assert_expr(expr: ast.expr) -> AssertionKind:
    if _is_truthy_constant(expr):
        return "constant"
    if isinstance(expr, ast.Compare) and len(expr.ops) == 1:
        op, right = expr.ops[0], expr.comparators[0]
        if isinstance(op, ast.IsNot) and isinstance(right, ast.Constant) and right.value is None:
            return "not_none"
        if isinstance(op, ast.Eq | ast.Is) and ast.dump(expr.left) == ast.dump(right):
            return "self_compare"
    return "other"


def _classify_call(call: ast.Call) -> AssertionKind | None:
    """Return the assertion kind if `call` is an assertion-like call, else None."""
    full = dotted_name(call.func)
    method = full.rsplit(".", 1)[-1]
    if method == "assertIsNotNone":
        return "not_none"
    if method == "assertTrue" and call.args and _is_truthy_constant(call.args[0]):
        return "constant"
    if method.startswith("assert"):  # assertEqual, assert_called_once, assertRaises, ...
        return "other"
    if full in ("pytest.fail", "pytest.raises", "pytest.warns", "pytest.deprecated_call"):
        return "other"
    return None


def collect_assertions(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[AssertionInfo]:
    """Every assertion-like construct in a test body, in source order."""
    found: list[AssertionInfo] = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            found.append(AssertionInfo(node.lineno, _classify_assert_expr(node.test)))
        elif isinstance(node, ast.Call):
            kind = _classify_call(node)
            if kind is not None:
                found.append(AssertionInfo(node.lineno, kind))
    found.sort(key=lambda a: a.line)
    return found

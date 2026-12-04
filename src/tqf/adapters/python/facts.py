"""Extracts language-neutral `TestFacts` from a Python test function (`ast`)."""

from __future__ import annotations

import ast

from tqf.core.models import AssertionInfo, AssertionKind, SkipInfo, TestFacts

_FuncDef = ast.FunctionDef | ast.AsyncFunctionDef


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


# --- assertions ---------------------------------------------------------------------------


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


def collect_assertions(fn: _FuncDef) -> list[AssertionInfo]:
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


# --- skips --------------------------------------------------------------------------------

# name -> index of the positional argument holding the reason (None: keyword `reason=` only)
_SKIP_MARKERS: dict[str, int | None] = {
    "pytest.mark.skip": 0,
    "pytest.mark.skipif": 1,
    "pytest.mark.xfail": None,
    "mark.skip": 0,
    "mark.skipif": 1,
    "mark.xfail": None,
    "unittest.skip": 0,
    "unittest.skipIf": 1,
    "unittest.skipUnless": 1,
    "skip": 0,
    "skipIf": 1,
    "skipUnless": 1,
}
_NO_REASON_POSSIBLE = {"unittest.expectedFailure", "expectedFailure"}
_SKIP_CALLS = {"pytest.skip", "pytest.xfail", "self.skipTest"}


def _has_reason(call: ast.Call, positional_index: int | None) -> bool:
    candidates: list[ast.expr] = [kw.value for kw in call.keywords if kw.arg == "reason"]
    if positional_index is not None and len(call.args) > positional_index:
        candidates.append(call.args[positional_index])
    for c in candidates:
        if not isinstance(c, ast.Constant):
            return True  # dynamic reason (variable, f-string): trust it
        if isinstance(c.value, str) and c.value.strip():
            return True
    return False


def collect_skips(fn: _FuncDef, cls: ast.ClassDef | None) -> list[SkipInfo]:
    skips: list[SkipInfo] = []
    inherited = cls.decorator_list if cls else []  # class-level markers apply to every method
    for dec in [*inherited, *fn.decorator_list]:
        call = dec if isinstance(dec, ast.Call) else None
        name = dotted_name(call.func if call else dec)
        if name in _NO_REASON_POSSIBLE:
            skips.append(SkipInfo(dec.lineno, f"@{name}", has_reason=False, can_have_reason=False))
        elif name in _SKIP_MARKERS:
            has = call is not None and _has_reason(call, _SKIP_MARKERS[name])
            skips.append(SkipInfo(dec.lineno, f"@{name}", has_reason=has))
    for node in ast.walk(fn):
        if isinstance(node, ast.Call) and (name := dotted_name(node.func)) in _SKIP_CALLS:
            skips.append(SkipInfo(node.lineno, f"{name}()", has_reason=_has_reason(node, 0)))
    return skips


def extract_facts(fn: _FuncDef, cls: ast.ClassDef | None = None) -> TestFacts:
    return TestFacts(assertions=collect_assertions(fn), skips=collect_skips(fn, cls))

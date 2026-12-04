"""Static rule catalog (TQ0xx). Phase 1: TQ001, TQ002, TQ004."""

from __future__ import annotations

import ast

from tqf.analyzers.static.astutil import collect_assertions, dotted_name
from tqf.core.models import Finding, TestCase
from tqf.core.rule import Rule


class NoAssertion(Rule):
    id = "TQ001"
    title = "Test has no assertion"
    default_severity = "error"

    def check(self, test: TestCase) -> list[Finding]:
        if collect_assertions(test.node):
            return []
        return [
            self.finding(test, test.line, "Test has no assertion; it cannot fail on wrong behavior")
        ]


class TrivialAssertion(Rule):
    id = "TQ002"
    title = "Trivial assertion"
    default_severity = "warn"

    def check(self, test: TestCase) -> list[Finding]:
        assertions = collect_assertions(test.node)
        has_meaningful = any(a.kind == "other" for a in assertions)
        findings: list[Finding] = []
        for a in assertions:
            if a.kind == "constant":
                findings.append(
                    self.finding(test, a.line, "Assertion on a constant is always true")
                )
            elif a.kind == "self_compare":
                findings.append(
                    self.finding(test, a.line, "Assertion compares a value with itself")
                )
            elif a.kind == "not_none" and not has_meaningful:
                findings.append(
                    self.finding(
                        test,
                        a.line,
                        "`is not None` is the only check; it does not verify the value",
                    )
                )
        return findings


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
_ALWAYS_UNDOCUMENTED = {"unittest.expectedFailure", "expectedFailure"}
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


class UndocumentedSkip(Rule):
    id = "TQ004"
    title = "skip/xfail without a documented reason"
    default_severity = "warn"

    def check(self, test: TestCase) -> list[Finding]:
        findings: list[Finding] = []

        for dec in test.decorators:
            call = dec if isinstance(dec, ast.Call) else None
            name = dotted_name(call.func if call else dec)
            if name in _ALWAYS_UNDOCUMENTED:
                findings.append(self.finding(test, dec.lineno, f"@{name} cannot carry a reason"))
            elif name in _SKIP_MARKERS:
                if call is None or not _has_reason(call, _SKIP_MARKERS[name]):
                    findings.append(self.finding(test, dec.lineno, f"@{name} without a reason"))

        for node in ast.walk(test.node):
            if isinstance(node, ast.Call) and dotted_name(node.func) in _SKIP_CALLS:
                if not _has_reason(node, 0):
                    name = dotted_name(node.func)
                    findings.append(
                        self.finding(test, node.lineno, f"{name}() called without a reason")
                    )
        return findings


BUILTIN_RULES: tuple[type[Rule], ...] = (NoAssertion, TrivialAssertion, UndocumentedSkip)

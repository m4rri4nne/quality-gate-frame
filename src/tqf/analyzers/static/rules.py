"""Static rule catalog (TQ0xx). Rules read `TestCase.facts` only, so they work for any language.

Phase 1: TQ001, TQ002, TQ004, TQ005.
"""

from __future__ import annotations

from tqf.core.models import Finding, TestCase
from tqf.core.rule import Rule


class NoAssertion(Rule):
    id = "TQ001"
    title = "Test has no assertion"
    default_severity = "error"

    def check(self, test: TestCase) -> list[Finding]:
        if test.facts.assertions:
            return []
        return [
            self.finding(test, test.line, "Test has no assertion; it cannot fail on wrong behavior")
        ]


class TrivialAssertion(Rule):
    id = "TQ002"
    title = "Trivial assertion"
    default_severity = "warn"

    def check(self, test: TestCase) -> list[Finding]:
        assertions = test.facts.assertions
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
                        "`not null` is the only check; it does not verify the value",
                    )
                )
        return findings


class UndocumentedSkip(Rule):
    id = "TQ004"
    title = "skip/xfail without a documented reason"
    default_severity = "warn"

    def check(self, test: TestCase) -> list[Finding]:
        findings: list[Finding] = []
        for skip in test.facts.skips:
            if not skip.can_have_reason:
                findings.append(
                    self.finding(test, skip.line, f"{skip.marker} cannot carry a reason")
                )
            elif not skip.has_reason:
                findings.append(self.finding(test, skip.line, f"{skip.marker} without a reason"))
        return findings


class TooManyAssertions(Rule):
    id = "TQ005"
    title = "Test has too many assertions"
    default_severity = "info"
    max_assertions = 10

    def check(self, test: TestCase) -> list[Finding]:
        total = len(test.facts.assertions)
        if total <= self.max_assertions:
            return []
        message = f"{total} assertions (limit {self.max_assertions}); consider splitting the test"
        return [self.finding(test, test.line, message)]


BUILTIN_RULES: tuple[type[Rule], ...] = (
    NoAssertion,
    TrivialAssertion,
    UndocumentedSkip,
    TooManyAssertions,
)

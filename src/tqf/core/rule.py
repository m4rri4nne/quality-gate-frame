"""Base class for static rules."""

from __future__ import annotations

from typing import ClassVar

from tqf.core.models import SEVERITY_PENALTY, Finding, Severity, TestCase


class Rule:
    id: ClassVar[str]
    title: ClassVar[str]
    default_severity: ClassVar[Severity]
    languages: ClassVar[tuple[str, ...]] = ("python",)  # TestCase.language values it understands

    def check(self, test: TestCase) -> list[Finding]:
        raise NotImplementedError

    def finding(self, test: TestCase, line: int, message: str) -> Finding:
        return Finding(
            rule_id=self.id,
            severity=self.default_severity,
            file=test.file,
            line=line,
            test=test.qualified_name,
            message=message,
            penalty=SEVERITY_PENALTY[self.default_severity],
            source="static",
        )

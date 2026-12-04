"""Core data contracts shared by every layer (static, dynamic, agent)."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["info", "warn", "error"]

# Default penalty (points off a 0-100 score) per severity. Scoring itself is Phase 2.
SEVERITY_PENALTY: dict[str, float] = {"info": 2.0, "warn": 8.0, "error": 20.0}
SEVERITY_ORDER: dict[str, int] = {"info": 0, "warn": 1, "error": 2}


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: Severity
    file: str
    line: int
    test: str
    message: str
    penalty: float = 0.0
    source: str = "static"  # static | flaky | mutation | agent


@dataclass
class TestCase:
    """A single test function discovered by an adapter."""

    __test__ = False  # keep pytest from trying to collect this class

    name: str
    file: str
    line: int
    end_line: int
    node: ast.FunctionDef | ast.AsyncFunctionDef
    class_node: ast.ClassDef | None = None

    @property
    def class_name(self) -> str | None:
        return self.class_node.name if self.class_node else None

    @property
    def qualified_name(self) -> str:
        return f"{self.class_name}::{self.name}" if self.class_node else self.name

    @property
    def decorators(self) -> list[ast.expr]:
        """Decorators on the test itself plus those inherited from its class."""
        inherited = self.class_node.decorator_list if self.class_node else []
        return [*inherited, *self.node.decorator_list]


@dataclass
class Report:
    tests: list[TestCase] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # files that could not be parsed

    def count(self, severity: Severity) -> int:
        return sum(1 for f in self.findings if f.severity == severity)

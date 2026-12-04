"""Orchestrates adapters -> rules and produces a Report."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from tqf.adapters.pytest import PytestAdapter
from tqf.analyzers.static.rules import BUILTIN_RULES
from tqf.core.models import Finding, Report
from tqf.core.rule import Rule


def load_rules() -> list[Rule]:
    """Phase 2 will add entry-point (`tqf.rules`) discovery and config filtering here."""
    return [cls() for cls in BUILTIN_RULES]


class Engine:
    def __init__(self, rules: Iterable[Rule] | None = None, adapter: PytestAdapter | None = None):
        self.rules = list(rules) if rules is not None else load_rules()
        self.adapter = adapter or PytestAdapter()

    def analyze(self, paths: Sequence[Path]) -> Report:
        report = Report()
        for path in self.adapter.find_files(paths):
            try:
                tests = self.adapter.parse_file(path)
            except (SyntaxError, UnicodeDecodeError) as exc:
                report.errors.append(f"{path.as_posix()}: {exc}")
                continue
            report.files.append(path.as_posix())
            report.tests.extend(tests)

        findings: list[Finding] = []
        for test in report.tests:
            for rule in self.rules:
                findings.extend(rule.check(test))
        report.findings = sorted(findings, key=lambda f: (f.file, f.line, f.rule_id))
        return report

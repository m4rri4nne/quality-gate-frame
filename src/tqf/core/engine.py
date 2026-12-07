"""Orchestrates adapters -> rules and produces a Report."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from tqf.adapters.base import Adapter
from tqf.adapters.csharp import CSharpAdapter
from tqf.adapters.python import PytestAdapter
from tqf.adapters.results import load_runs
from tqf.adapters.typescript import TypeScriptAdapter
from tqf.analyzers.base import Analyzer
from tqf.analyzers.dynamic.data_constraint import DataConstraintAnalyzer
from tqf.analyzers.dynamic.duration import DurationAnalyzer
from tqf.analyzers.static.rules import BUILTIN_RULES
from tqf.core.context import RunContext
from tqf.core.models import Failure, Finding, Report, RunResult
from tqf.core.rule import Rule


def load_rules() -> list[Rule]:
    """Phase 2 will add entry-point (`tqf.rules`) discovery and config filtering here."""
    return [cls() for cls in BUILTIN_RULES]


def _failure(ctx: RunContext, result: RunResult) -> Failure:
    test = ctx.lookup(result.classname, result.name)
    if test is None:
        name = "::".join(p for p in (result.classname, result.name) if p)
        return Failure(name, result.outcome, result.message)
    # keep the result's arguments, so parametrized cases stay distinguishable
    name = result.name if test.language == "typescript" else result.name.rsplit(".", 1)[-1]
    if test.class_name and test.language != "typescript":
        name = f"{test.class_name}::{name}"
    return Failure(name, result.outcome, result.message, test.file, test.line)


class Engine:
    def __init__(
        self,
        rules: Iterable[Rule] | None = None,
        adapters: Iterable[Adapter] | None = None,
        analyzers: Iterable[Analyzer] | None = None,
    ):
        self.rules = list(rules) if rules is not None else load_rules()
        self.adapters: list[Adapter] = (
            list(adapters)
            if adapters is not None
            else [PytestAdapter(), CSharpAdapter(), TypeScriptAdapter()]
        )
        self.analyzers: list[Analyzer] = (
            list(analyzers)
            if analyzers is not None
            else [DurationAnalyzer(), DataConstraintAnalyzer()]
        )

    def analyze(self, paths: Sequence[Path], junit: Sequence[str] = ()) -> Report:
        """Static pass over `paths`; plus the dynamic analyzers when JUnit globs are given."""
        report = Report()
        for adapter in self.adapters:
            for path in adapter.find_files(paths):
                try:
                    tests = adapter.parse_file(path)
                except (SyntaxError, UnicodeDecodeError) as exc:
                    report.errors.append(f"{path.as_posix()}: {exc}")
                    continue
                report.files.append(path.as_posix())
                report.tests.extend(tests)

        findings: list[Finding] = []
        for test in report.tests:
            for rule in self.rules:
                findings.extend(rule.check(test))

        if junit:
            runs, run_errors = load_runs(list(junit))
            report.errors.extend(run_errors)
            if not runs:
                report.notes.append("no JUnit results matched; dynamic analyzers skipped")
            else:
                ctx = RunContext(tests=report.tests, runs=runs)
                orphans = sum(
                    1 for r in runs[-1].results if ctx.lookup(r.classname, r.name) is None
                )
                report.notes.append(f"{len(runs)} run(s) read; latest: {runs[-1].source}")
                if orphans:
                    report.notes.append(
                        f"{orphans} result(s) in the latest run match no discovered test (ignored)"
                    )
                report.failures = [
                    _failure(ctx, r) for r in runs[-1].results if r.outcome in ("failed", "error")
                ]
                for analyzer in self.analyzers:
                    result = analyzer.run(ctx)
                    findings.extend(result.findings)
                    report.metrics.extend(result.metrics)

        report.findings = sorted(findings, key=lambda f: (f.file, f.line, f.rule_id))
        return report

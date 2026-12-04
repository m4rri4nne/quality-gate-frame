"""DataConstraintAnalyzer: tests that cannot run because test data is missing.

DORA: "test data doesn't limit or constrain the automated tests that teams can run".
Measured as the share of tests that ran without being blocked by data, from the latest run.

A result counts as blocked when it was skipped, errored or failed and its message matches one of
`patterns` (regexes, case-insensitive): "no dataset", FileNotFoundError, connection refused...

Findings: TQ110  test blocked by missing test data (warn if skipped, error if errored/failed)
Metrics:  self_sufficient_tests_pct (>= `min_self_sufficient_pct`), data_blocked_tests
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

from tqf.core.context import RunContext
from tqf.core.models import SEVERITY_PENALTY, AnalysisResult, Finding, Metric, RunResult, Severity

DEFAULT_PATTERNS = [
    r"no (test )?data(set)?",
    r"(missing|unavailable|stale|empty) (test )?data(set)?",
    r"(requires?|needs?|waiting for) (the )?(test )?data(set)?",
    r"FileNotFound(Error|Exception)",
    r"No such file or directory",
    r"no such table",
    r"relation .* does not exist",
    r"connection refused",
    r"could not connect",
]


class DataConstraintConfig(BaseModel):
    patterns: list[str] = Field(default_factory=lambda: list(DEFAULT_PATTERNS))
    min_self_sufficient_pct: float = Field(default=90.0, ge=0, le=100)

    @field_validator("patterns")
    @classmethod
    def _compilable(cls, patterns: list[str]) -> list[str]:
        for p in patterns:
            try:
                re.compile(p)
            except re.error as exc:
                raise ValueError(f"invalid regex {p!r}: {exc}") from exc
        return patterns


class DataConstraintAnalyzer:
    name = "data_constraint"

    def __init__(self, cfg: DataConstraintConfig | None = None):
        self.cfg = cfg or DataConstraintConfig()
        self._regexes = [re.compile(p, re.IGNORECASE) for p in self.cfg.patterns]

    def _blocked_by(self, r: RunResult) -> str | None:
        if r.outcome == "passed" or not r.message:
            return None
        return next((m.group(0) for rx in self._regexes if (m := rx.search(r.message))), None)

    def run(self, ctx: RunContext) -> AnalysisResult:
        result = AnalysisResult()
        if not ctx.runs:
            return result

        # per discovered test: first blocking result wins (a parametrized test counts once)
        seen: dict[tuple[str, str], bool] = {}
        for r in ctx.runs[-1].results:
            test = ctx.lookup(r.classname, r.name)
            if test is None:
                continue
            key = (test.file, test.qualified_name)
            if seen.get(key):
                continue
            hit = self._blocked_by(r)
            seen[key] = hit is not None
            if hit is not None:
                severity: Severity = "warn" if r.outcome == "skipped" else "error"
                result.findings.append(
                    Finding(
                        rule_id="TQ110",
                        severity=severity,
                        file=test.file,
                        line=test.line,
                        test=test.qualified_name,
                        message=f"Blocked by test data ({r.outcome}): {r.message[:120]}",
                        penalty=SEVERITY_PENALTY[severity],
                        source="data",
                    )
                )

        total = len(seen)
        blocked = sum(seen.values())
        pct = 100.0 if total == 0 else round(100.0 * (total - blocked) / total, 1)
        result.metrics = [
            Metric(
                "self_sufficient_tests_pct",
                pct,
                "%",
                self.cfg.min_self_sufficient_pct,
                direction="min",
            ),
            Metric("data_blocked_tests", float(blocked), "tests"),
        ]
        return result

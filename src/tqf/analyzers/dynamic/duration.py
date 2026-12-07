"""DurationAnalyzer: slow tests, duration regressions and the suite time budget.

DORA: "keep the test suite fast; feedback in less than ten minutes".

Findings (per test, from the latest run):
  TQ101  test slower than `slow_test_seconds` (error from `very_slow_test_seconds`)
  TQ102  test much slower than its own history (`regression_factor` x median of earlier runs)
Metrics (suite level):
  suite_duration      sum of test times in the latest run, checked against `suite_budget_seconds`
  slow_tests          number of TQ101 findings
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from pydantic import BaseModel, Field

from tqf.core.context import RunContext
from tqf.core.models import (
    SEVERITY_PENALTY,
    AnalysisResult,
    Finding,
    Metric,
    Run,
    Severity,
    TestCase,
)


class DurationConfig(BaseModel):
    slow_test_seconds: float = Field(default=1.0, gt=0)
    very_slow_test_seconds: float = Field(default=10.0, gt=0)
    suite_budget_seconds: float = Field(default=600.0, gt=0)  # DORA: < 10 minutes
    regression_factor: float = Field(default=2.0, gt=1)
    regression_min_delta_seconds: float = Field(default=0.5, ge=0)  # ignore noise on tiny tests
    min_history: int = Field(default=3, ge=1)  # earlier runs needed before judging a regression
    max_slow_tests: int | None = Field(default=None, ge=0)  # None: no limit


def _per_test(ctx: RunContext, run: Run) -> tuple[dict[tuple[str, str], float], int]:
    """Total seconds per discovered test in `run` (parametrized cases summed), + orphan count."""
    totals: dict[tuple[str, str], float] = defaultdict(float)
    orphans = 0
    for r in run.results:
        test = ctx.lookup(r.classname, r.name)
        if test is None:
            orphans += 1
        elif r.outcome != "skipped":
            totals[(test.file, test.qualified_name)] += r.duration
    return dict(totals), orphans


class DurationAnalyzer:
    name = "duration"

    def __init__(self, cfg: DurationConfig | None = None):
        self.cfg = cfg or DurationConfig()

    def run(self, ctx: RunContext) -> AnalysisResult:
        result = AnalysisResult()
        if not ctx.runs:
            return result

        latest, history = ctx.runs[-1], ctx.runs[:-1]
        latest_times, _ = _per_test(ctx, latest)
        past = [_per_test(ctx, r)[0] for r in history]
        by_key: dict[tuple[str, str], TestCase] = {(t.file, t.qualified_name): t for t in ctx.tests}

        slow = 0
        for key, secs in sorted(latest_times.items()):
            test = by_key[key]
            if secs >= self.cfg.slow_test_seconds:
                slow += 1
                result.findings.append(self._slow(test, secs))
            earlier = [p[key] for p in past if key in p]
            if len(earlier) >= self.cfg.min_history:
                baseline = median(earlier)
                grew = secs - baseline
                if (
                    secs > baseline * self.cfg.regression_factor
                    and grew >= self.cfg.regression_min_delta_seconds
                ):
                    result.findings.append(self._regression(test, secs, baseline))

        result.metrics = [
            Metric("suite_duration", round(latest.duration, 3), "s", self.cfg.suite_budget_seconds),
            Metric("slow_tests", float(slow), "tests", self.cfg.max_slow_tests),
        ]
        return result

    def _slow(self, test: TestCase, secs: float) -> Finding:
        severity: Severity = "error" if secs >= self.cfg.very_slow_test_seconds else "warn"
        return Finding(
            rule_id="TQ101",
            severity=severity,
            file=test.file,
            line=test.line,
            test=test.qualified_name,
            message=f"Slow test: {secs:.2f}s (limit {self.cfg.slow_test_seconds:g}s)",
            penalty=SEVERITY_PENALTY[severity],
            source="duration",
        )

    def _regression(self, test: TestCase, secs: float, baseline: float) -> Finding:
        return Finding(
            rule_id="TQ102",
            severity="warn",
            file=test.file,
            line=test.line,
            test=test.qualified_name,
            message=(
                f"Duration regression: {secs:.2f}s vs median {baseline:.2f}s "
                f"({secs / baseline:.1f}x slower)"
            ),
            penalty=SEVERITY_PENALTY["warn"],
            source="duration",
        )

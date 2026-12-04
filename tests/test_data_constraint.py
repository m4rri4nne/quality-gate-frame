from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from tqf.adapters.python import PytestAdapter
from tqf.adapters.results.junit import parse_junit
from tqf.analyzers.dynamic.data_constraint import DataConstraintAnalyzer, DataConstraintConfig
from tqf.core.context import RunContext
from tqf.core.engine import Engine
from tqf.core.models import Outcome, Run, RunResult

SOURCE = "\n".join(f"def test_{n}(): assert 1" for n in "abcd")


def ctx_with(*results: tuple[str, Outcome, str]) -> RunContext:
    tests = PytestAdapter().parse_source(SOURCE, "tests/test_x.py")
    rs = tuple(RunResult("tests.test_x", name, outcome, 0.1, msg) for name, outcome, msg in results)
    return RunContext(tests, [Run("r", datetime(2026, 12, 1, tzinfo=UTC), rs)])


def test_blocked_results_become_findings_and_metrics() -> None:
    ctx = ctx_with(
        ("test_a", "passed", ""),
        ("test_b", "skipped", "no dataset for customers"),
        ("test_c", "error", "FileNotFoundError: data/prices.csv"),
        ("test_d", "failed", "assert 1 == 2"),  # real failure, not a data problem
    )
    result = DataConstraintAnalyzer().run(ctx)
    assert [(f.test, f.severity) for f in result.findings] == [
        ("test_b", "warn"),
        ("test_c", "error"),
    ]
    metrics = {m.name: m for m in result.metrics}
    assert metrics["self_sufficient_tests_pct"].value == 50.0
    assert metrics["self_sufficient_tests_pct"].ok is False  # 50 < default minimum of 90
    assert metrics["data_blocked_tests"].value == 2


def test_parametrized_cases_count_the_test_once() -> None:
    ctx = ctx_with(
        ("test_a[1]", "skipped", "no data"),
        ("test_a[2]", "skipped", "no data"),
        ("test_b", "passed", ""),
    )
    result = DataConstraintAnalyzer().run(ctx)
    assert len(result.findings) == 1
    assert result.metrics[0].value == 50.0


def test_custom_patterns_and_threshold() -> None:
    cfg = DataConstraintConfig(patterns=[r"SEED-\d+"], min_self_sufficient_pct=50)
    ctx = ctx_with(("test_a", "skipped", "needs SEED-42"), ("test_b", "skipped", "no dataset"))
    result = DataConstraintAnalyzer(cfg).run(ctx)
    assert [f.test for f in result.findings] == ["test_a"]  # default patterns are replaced
    assert result.metrics[0].ok is True  # 75% >= 50%


def test_invalid_regex_is_rejected_and_no_runs_is_empty() -> None:
    with pytest.raises(ValidationError):
        DataConstraintConfig(patterns=["("])
    assert DataConstraintAnalyzer().run(RunContext([], [])).metrics == []


def test_junit_parser_keeps_skip_and_error_messages(tmp_path: Path) -> None:
    f = tmp_path / "j.xml"
    f.write_text(
        '<testsuite><testcase classname="m" name="s"><skipped message="no   dataset"/></testcase>'
        '<testcase classname="m" name="e"><error>FileNotFoundError:\n  x.csv</error></testcase>'
        "</testsuite>",
        encoding="utf-8",
    )
    assert [r.message for r in parse_junit(f).results] == [
        "no dataset",
        "FileNotFoundError: x.csv",
    ]


def test_engine_end_to_end_on_example_reports() -> None:
    root = Path(__file__).parent.parent / "examples"
    report = Engine().analyze([root / "bad_tests"], junit=[str(root / "reports" / "junit-*.xml")])
    blocked = {f.test for f in report.findings if f.rule_id == "TQ110"}
    assert blocked == {"test_discount_applied", "CartTests::test_total"}
    pct = next(m for m in report.metrics if m.name == "self_sufficient_tests_pct")
    assert pct.value == 50.0 and pct.direction == "min"

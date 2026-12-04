from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from tqf.adapters.python import PytestAdapter
from tqf.adapters.results import load_runs
from tqf.adapters.results.junit import parse_junit
from tqf.analyzers.dynamic.duration import DurationAnalyzer, DurationConfig
from tqf.core.context import RunContext
from tqf.core.engine import Engine
from tqf.core.models import Run, RunResult

SOURCE = """
def test_a(): assert 1
def test_b(): assert 1
class TestC:
    def test_c(self): assert 1
"""


def discovered(file: str = "tests/test_login.py"):  # type: ignore[no-untyped-def]
    return PytestAdapter().parse_source(SOURCE, file)


def make_run(day: int, **times: float) -> Run:
    """times: key `test_a` -> function, `TestC.test_c` -> method (classname test_login[.Class])."""
    results = []
    for key, secs in times.items():
        cls, _, name = key.rpartition(".")
        classname = f"tests.test_login.{cls}" if cls else "tests.test_login"
        results.append(RunResult(classname, name, "passed", secs))
    return Run(f"run{day}", datetime(2026, 12, day, tzinfo=UTC), tuple(results))


# --- ID mapper -----------------------------------------------------------------------


def test_lookup_function_method_and_params() -> None:
    ctx = RunContext(discovered())
    assert ctx.lookup("tests.test_login", "test_a[chrome-1]").name == "test_a"  # type: ignore[union-attr]
    c = ctx.lookup("tests.test_login.TestC", "test_c")
    assert c is not None and c.qualified_name == "TestC::test_c"


def test_lookup_tolerates_different_rootdir_and_misses_orphans() -> None:
    ctx = RunContext(discovered("examples/bad/test_login.py"))
    assert ctx.lookup("test_login", "test_a") is not None  # rootdir was examples/bad
    assert ctx.lookup("test_login", "test_deleted") is None


def test_lookup_ambiguous_returns_none() -> None:
    both = discovered("x/test_login.py") + discovered("y/test_login.py")
    assert RunContext(both).lookup("test_login", "test_a") is None
    assert RunContext(both).lookup("x.test_login", "test_a") is not None


# --- JUnit parser --------------------------------------------------------------------


def test_parse_junit_outcomes_and_timestamp(tmp_path: Path) -> None:
    f = tmp_path / "junit.xml"
    f.write_text(
        """<testsuites><testsuite timestamp="2026-12-01T10:00:00">
        <testcase classname="m" name="ok" time="1.5"/>
        <testcase classname="m" name="bad" time="0.1"><failure/></testcase>
        <testcase classname="m" name="err" time="0"><error/></testcase>
        <testcase classname="m" name="skip" time="0"><skipped/></testcase>
        </testsuite></testsuites>""",
        encoding="utf-8",
    )
    run = parse_junit(f)
    assert [r.outcome for r in run.results] == ["passed", "failed", "error", "skipped"]
    assert run.timestamp == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert run.duration == 1.6


def test_load_runs_orders_by_timestamp_and_reports_bad_files(tmp_path: Path) -> None:
    for name, ts in (("b.xml", "2026-12-02T00:00:00"), ("a.xml", "2026-12-03T00:00:00")):
        (tmp_path / name).write_text(
            f'<testsuite timestamp="{ts}"><testcase classname="m" name="t" time="1"/></testsuite>',
            encoding="utf-8",
        )
    (tmp_path / "broken.xml").write_text("<testsuite", encoding="utf-8")
    runs, errors = load_runs([str(tmp_path / "*.xml")])
    assert [Path(r.source).name for r in runs] == ["b.xml", "a.xml"]  # by timestamp, not name
    assert len(errors) == 1 and "broken.xml" in errors[0]


# --- DurationAnalyzer ----------------------------------------------------------------


def analyze(runs: list[Run], **cfg: float) -> tuple[list[str], dict[str, float]]:
    result = DurationAnalyzer(DurationConfig(**cfg)).run(RunContext(discovered(), runs))
    return (
        [f"{f.rule_id}:{f.test}:{f.severity}" for f in result.findings],
        {m.name: m.value for m in result.metrics},
    )


def test_slow_test_warn_and_error_levels() -> None:
    findings, metrics = analyze([make_run(1, test_a=1.5, test_b=0.1, **{"TestC.test_c": 12.0})])
    assert findings == ["TQ101:TestC::test_c:error", "TQ101:test_a:warn"]
    assert metrics == {"suite_duration": 13.6, "slow_tests": 2}


def test_parametrized_cases_are_summed() -> None:
    run = Run(
        "r",
        datetime(2026, 12, 1, tzinfo=UTC),
        (
            RunResult("tests.test_login", "test_a[1]", "passed", 0.6),
            RunResult("tests.test_login", "test_a[2]", "passed", 0.6),
        ),
    )
    findings, _ = analyze([run])
    assert findings == ["TQ101:test_a:warn"]


def test_regression_needs_history_factor_and_absolute_delta() -> None:
    history = [make_run(d, test_a=0.2, test_b=0.001) for d in (1, 2, 3)]
    # test_a: 0.2 -> 0.9 (4.5x, +0.7s) regresses; test_b: 0.001 -> 0.01 (10x but tiny) does not
    findings, _ = analyze([*history, make_run(4, test_a=0.9, test_b=0.01)])
    assert findings == ["TQ102:test_a:warn"]
    # only 2 earlier runs: not enough history to judge
    findings, _ = analyze([*history[:2], make_run(4, test_a=0.9)])
    assert findings == []


def test_suite_budget_threshold_and_empty_runs() -> None:
    result = DurationAnalyzer(DurationConfig(suite_budget_seconds=1)).run(
        RunContext(discovered(), [make_run(1, test_a=0.7, test_b=0.7)])
    )
    suite = next(m for m in result.metrics if m.name == "suite_duration")
    assert suite.ok is False
    assert DurationAnalyzer().run(RunContext(discovered(), [])).metrics == []


def test_engine_end_to_end_on_example_reports() -> None:
    root = Path(__file__).parent.parent / "examples"
    report = Engine().analyze([root / "bad_tests"], junit=[str(root / "reports" / "junit-*.xml")])
    dynamic = {(f.rule_id, f.test) for f in report.findings if f.source == "duration"}
    assert dynamic == {
        ("TQ101", "test_add_runs"),
        ("TQ101", "test_total_sums_items"),
        ("TQ102", "test_total_sums_items"),
    }
    assert any("match no discovered test" in n for n in report.notes)  # the orphan

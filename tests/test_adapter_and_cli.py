from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from tqf.adapters.python import PytestAdapter
from tqf.cli import app
from tqf.core.engine import Engine

EXAMPLES = Path(__file__).parent.parent / "examples" / "bad_tests"


def test_adapter_discovers_functions_and_class_methods_only() -> None:
    src = """
def test_a(): pass
def helper(): pass
async def test_async(): pass
class TestB:
    def test_b(self): pass
    def not_a_test(self): pass
class Plain:
    def test_hidden(self): pass
"""
    names = [t.qualified_name for t in PytestAdapter().parse_source(src)]
    assert names == ["test_a", "test_async", "TestB::test_b"]


def test_engine_reports_expected_findings_on_example_repo() -> None:
    report = Engine().analyze([EXAMPLES])
    by_test = {(f.test, f.rule_id) for f in report.findings}

    expected = {
        ("test_add_runs", "TQ001"),
        ("test_total_always_passes", "TQ002"),
        ("test_total_not_none", "TQ002"),
        ("test_total_equals_itself", "TQ002"),
        ("test_discount_skipped", "TQ004"),
        ("test_negative_price_xfail", "TQ004"),
        ("test_skip_in_body", "TQ004"),
        ("TestSkipReasons::test_blank_reason", "TQ004"),
        ("CartTests::test_add_no_check", "TQ001"),
        ("CartTests::test_assert_true_true", "TQ002"),
        ("CartTests::test_skipped", "TQ004"),
        ("CartTests::test_known_bug", "TQ004"),
    }
    assert by_test == expected

    flagged = {f.test for f in report.findings}
    for good in (
        "test_total_sums_items",
        "test_discount_applied",
        "test_empty_cart_raises",
        "test_mock_called",
        "test_coupon",
        "CartTests::test_total",
    ):
        assert good not in flagged


def test_unparsable_file_is_reported_not_fatal(tmp_path: Path) -> None:
    (tmp_path / "test_broken.py").write_text("def test_x(:\n", encoding="utf-8")
    report = Engine().analyze([tmp_path])
    assert len(report.errors) == 1 and report.tests == []


def test_cli_analyze_and_rules() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["analyze", str(EXAMPLES)])
    assert result.exit_code == 0
    assert "TQ001" in result.output and "TQ004" in result.output

    result = runner.invoke(app, ["rules"])
    assert result.exit_code == 0 and "TQ002" in result.output

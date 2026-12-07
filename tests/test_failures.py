from pathlib import Path

from rich.console import Console

from tqf.core.engine import Engine
from tqf.reporters import console as console_reporter


def test_failed_and_errored_tests_are_reported(tmp_path: Path) -> None:
    tests = tmp_path / "test_shop.py"
    tests.write_text("def test_total():\n    assert 1 == 2\n", encoding="utf-8")
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite>'
        '<testcase classname="test_shop" name="test_total[a]">'
        '<failure message="assert [/x] == 2"/></testcase>'
        '<testcase classname="gone" name="test_old"><error message="boom"/></testcase>'
        '<testcase classname="test_shop" name="test_ok"/>'
        '</testsuite>',
        encoding="utf-8",
    )

    report = Engine().analyze([tests], junit=[str(junit)])

    assert [(f.test, f.outcome, f.line) for f in report.failures] == [
        ("test_total[a]", "failed", 1),
        ("gone::test_old", "error", None),
    ]
    out = Console(record=True, width=200)
    console_reporter.render(report, out)
    text = out.export_text()
    assert "Failed tests (2)" in text
    assert "assert [/x] == 2" in text

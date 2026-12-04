from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from tqf.adapters.results import load_runs, parse_results
from tqf.core.context import strip_params

NUNIT3 = """<?xml version="1.0" encoding="utf-8"?>
<test-run id="0" result="Failed" start-time="2026-12-01 10:00:00Z" end-time="2026-12-01 10:00:05Z">
  <test-suite type="Assembly" name="MyApp.Tests.dll">
    <test-case name="Add(1,2)" fullname="MyApp.Tests.CartTests.Add(1,2)" methodname="Add"
               classname="MyApp.Tests.CartTests" result="Passed" duration="0.012"/>
    <test-case name="Add(2,2)" methodname="Add" classname="MyApp.Tests.CartTests"
               result="Passed" duration="0.003"/>
    <test-case name="LoadPrices" classname="MyApp.Tests.CartTests" result="Failed" label="Error"
               duration="0.5">
      <failure><message><![CDATA[System.IO.FileNotFoundException:
        data/prices.csv]]></message><stack-trace>at ...</stack-trace></failure>
    </test-case>
    <test-case name="Total" classname="MyApp.Tests.CartTests" result="Failed" duration="0.01">
      <failure><message>Expected: 3 But was: 4</message></failure>
    </test-case>
    <test-case name="Coupons" classname="MyApp.Tests.CartTests" result="Skipped" label="Ignored"
               duration="0">
      <properties><property name="_SKIPREASON" value="x"/></properties>
      <reason><message><![CDATA[no dataset for coupons]]></message></reason>
    </test-case>
  </test-suite>
</test-run>
"""

XUNIT2 = """<?xml version="1.0" encoding="utf-8"?>
<assemblies timestamp="12/01/2026 10:00:00">
  <assembly name="MyApp.Tests.dll" run-date="2026-12-01" run-time="10:00:00" total="4">
    <collection total="4" name="Test collection for MyApp.Tests.CartTests">
      <test name="MyApp.Tests.CartTests.Add(a: 1, b: 2)" type="MyApp.Tests.CartTests"
            method="Add" time="0.0123" result="Pass"/>
      <test name="MyApp.Tests.CartTests.Total" type="MyApp.Tests.CartTests" method="Total"
            time="0.5" result="Fail">
        <failure exception-type="Xunit.Sdk.EqualException">
          <message><![CDATA[Assert.Equal() Failure]]></message>
        </failure>
      </test>
      <test name="MyApp.Tests.CartTests.Coupons" type="MyApp.Tests.CartTests" method="Coupons"
            time="0" result="Skip"><reason><![CDATA[needs dataset coupons]]></reason></test>
    </collection>
  </assembly>
</assemblies>
"""


def write(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def test_nunit3_outcomes_messages_and_timestamp(tmp_path: Path) -> None:
    run = parse_results(write(tmp_path, "TestResult.xml", NUNIT3))
    assert run.timestamp == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert [(r.name, r.outcome) for r in run.results] == [
        ("Add(1,2)", "passed"),
        ("Add(2,2)", "passed"),
        ("LoadPrices", "error"),  # label="Error" is a setup/infrastructure error
        ("Total", "failed"),
        ("Coupons", "skipped"),
    ]
    assert run.results[0].classname == "MyApp.Tests.CartTests"
    assert run.results[0].duration == 0.012
    assert run.results[2].message == "System.IO.FileNotFoundException: data/prices.csv"
    assert run.results[3].message == "Expected: 3 But was: 4"
    assert run.results[4].message == "no dataset for coupons"


def test_xunit2_outcomes_names_and_timestamp(tmp_path: Path) -> None:
    run = parse_results(write(tmp_path, "xunit.xml", XUNIT2))
    assert run.timestamp == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert [(r.classname, r.name, r.outcome) for r in run.results] == [
        ("MyApp.Tests.CartTests", "Add(a: 1, b: 2)", "passed"),
        ("MyApp.Tests.CartTests", "Total", "failed"),
        ("MyApp.Tests.CartTests", "Coupons", "skipped"),
    ]
    assert run.results[1].message == "Assert.Equal() Failure"
    assert run.results[2].message == "needs dataset coupons"


def test_load_runs_mixes_formats_and_reports_unsupported(tmp_path: Path) -> None:
    write(tmp_path, "a-nunit.xml", NUNIT3)
    write(tmp_path, "b-xunit.xml", XUNIT2.replace("2026-12-01", "2026-12-02"))
    write(
        tmp_path,
        "c-junit.xml",
        '<testsuite><testcase classname="m" name="t" time="1"/></testsuite>',
    )
    write(tmp_path, "d-nunit2.xml", '<test-results name="old"/>')
    write(tmp_path, "e-other.xml", "<foo/>")
    runs, errors = load_runs([str(tmp_path / "*.xml")])
    assert len(runs) == 3
    assert len(errors) == 2
    assert "NUnit 2 is not supported" in next(e for e in errors if "d-nunit2" in e)
    assert "unsupported test result format" in next(e for e in errors if "e-other" in e)


def test_strip_params_handles_dotnet_arguments() -> None:
    assert strip_params("Add(1,2)") == "Add"
    assert strip_params("Add(a: 1, b: 2)") == "Add"
    assert strip_params("test_ok[chrome]") == "test_ok"
    assert strip_params("plain") == "plain"

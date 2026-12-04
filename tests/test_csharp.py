from __future__ import annotations

from pathlib import Path

from tqf.adapters.csharp import CSharpAdapter
from tqf.adapters.results import parse_results
from tqf.core.context import RunContext
from tqf.core.engine import Engine

EXAMPLES = Path(__file__).parent.parent / "examples"


def discover(source: str, file: str = "Tests/Cart.cs") -> list[tuple[str | None, str, str | None]]:
    tests = CSharpAdapter().parse_source(source, file)
    return [(t.class_name, t.name, t.namespace) for t in tests]


def test_file_scoped_namespace_and_attribute_variants() -> None:
    src = """
    namespace Shop.Tests;
    public class CartTests {
        [Test] public void A() {}
        [TestCase(1)] [TestCase(2)] public void B(int x) {}
        [NUnit.Framework.Test] public void C() {}
        [TestAttribute] public void D() {}
        [Fact] public async Task E() {}
        [Theory, InlineData(1)] public void F(int x) {}
        [TestMethod] public void G() {}
        [Category("x")] public void NotATest() {}
        public void AlsoNot() {}
    }
    """
    names = [n for _, n, _ in discover(src)]
    assert names == ["A", "B", "C", "D", "E", "F", "G"]
    assert {ns for _, _, ns in discover(src)} == {"Shop.Tests"}


def test_block_namespaces_nested_classes_and_structs() -> None:
    src = """
    namespace Outer { namespace Inner {
        class A { [Fact] void T1() {}
            class B { [Fact] void T2() {} } }
        struct S { [Fact] void T3() {} }
    } }
    namespace Other { class C { [Fact] void T4() {} } }
    """
    assert discover(src) == [
        ("A", "T1", "Outer.Inner"),
        ("A.B", "T2", "Outer.Inner"),
        ("S", "T3", "Outer.Inner"),
        ("C", "T4", "Other"),
    ]


def test_methods_outside_classes_and_attribute_lookalikes_are_ignored() -> None:
    assert discover("class A { [Obsolete] void T() {} [Testing] void U() {} }") == []


def test_lines_point_at_the_method_name() -> None:
    src = 'class A {\n  [Test]\n  [Category("x")]\n  public void T() {\n  }\n}\n'
    (test,) = CSharpAdapter().parse_source(src, "A.cs")
    assert (test.line, test.end_line, test.language) == (4, 5, "csharp")
    assert test.qualified_name == "A::T"


def test_find_files_skips_build_output(tmp_path: Path) -> None:
    for rel in ("src/A.cs", "obj/Debug/B.cs", "bin/C.cs", "src/notes.txt"):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("class X {}", encoding="utf-8")
    found = CSharpAdapter().find_files([tmp_path])
    assert [p.name for p in found] == ["A.cs"]


# --- result -> test mapping ------------------------------------------------------------


def lookup_names(src: str, results: list[tuple[str, str]]) -> list[str | None]:
    ctx = RunContext(CSharpAdapter().parse_source(src, "Tests/X.cs"))
    return [(t.qualified_name if (t := ctx.lookup(c, n)) else None) for c, n in results]


def test_lookup_namespace_class_params_and_nested_plus() -> None:
    src = (
        "namespace Shop.Tests { class CartTests { [Test] void Add() {} "
        "class In { [Fact] void T() {} } } }"
    )
    got = lookup_names(
        src,
        [
            ("Shop.Tests.CartTests", "Add(1,2)"),  # NUnit parametrized
            ("Shop.Tests.CartTests", "Add(a: 1, b: 2)"),  # xUnit theory
            ("Shop.Tests.CartTests+In", "T"),  # .NET nested class separator
            ("Shop.Tests.CartTests", "Missing"),
            ("Other.CartTests", "Add"),
        ],
    )
    assert got == ["CartTests::Add", "CartTests::Add", "CartTests.In::T", None, None]


def test_lookup_ambiguous_class_names_across_namespaces() -> None:
    a = CSharpAdapter().parse_source("namespace A { class T { [Test] void M() {} } }", "A.cs")
    b = CSharpAdapter().parse_source("namespace B { class T { [Test] void M() {} } }", "B.cs")
    ctx = RunContext(a + b)
    assert ctx.lookup("T", "M") is None  # short name matches both
    assert ctx.lookup("A.T", "M") is not None


# --- engine end to end ----------------------------------------------------------------


def test_engine_discovers_example_csharp_tests() -> None:
    report = Engine().analyze([EXAMPLES / "csharp_tests"])
    names = sorted(t.qualified_name for t in report.tests)
    assert names == [
        "CartTests::AddsItem",
        "CartTests::LoadsPrices",
        "CartTests::Sum",
        "CartTests::TotalIsComputed",
        "InventoryTests.Nested::HandlesEmpty",
        "InventoryTests::ReservesStock",
        "InventoryTests::Restocks",
    ]
    got = {(f.rule_id, f.test) for f in report.findings}
    assert got == {
        ("TQ001", "CartTests::TotalIsComputed"),  # only awaits a delay
        ("TQ002", "InventoryTests::ReservesStock"),  # Assert.True(true)
        ("TQ001", "InventoryTests.Nested::HandlesEmpty"),
        ("TQ004", "InventoryTests.Nested::HandlesEmpty"),  # [Fact(Skip = "")]
    }


def test_engine_dynamic_analysis_on_csharp_with_nunit_results() -> None:
    report = Engine().analyze(
        [EXAMPLES / "csharp_tests"],
        junit=[str(EXAMPLES / "reports_dotnet" / "TestResult-*.xml")],
    )
    got = {(f.rule_id, f.test) for f in report.findings if f.source != "static"}
    assert got == {
        ("TQ101", "CartTests::TotalIsComputed"),
        ("TQ102", "CartTests::TotalIsComputed"),
        ("TQ110", "CartTests::LoadsPrices"),
    }
    metrics = {m.name: m.value for m in report.metrics}
    assert metrics["self_sufficient_tests_pct"] == 75.0


def test_parse_results_classnames_match_discovery_names() -> None:
    run = parse_results(EXAMPLES / "reports_dotnet" / "TestResult-1.xml")
    ctx = RunContext(
        CSharpAdapter().parse_source(
            (EXAMPLES / "csharp_tests" / "CartTests.cs").read_text(), "CartTests.cs"
        )
    )
    mapped = [ctx.lookup(r.classname, r.name) is not None for r in run.results]
    assert mapped == [True, True, True, True, True, False]  # RemovedLongAgo is an orphan

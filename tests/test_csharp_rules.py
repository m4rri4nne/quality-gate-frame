"""The same TQ001/TQ002/TQ004 rules, applied to C# through the facts layer."""

from __future__ import annotations

import textwrap

from tqf.adapters.csharp import CSharpAdapter
from tqf.analyzers.static.rules import NoAssertion, TrivialAssertion, UndocumentedSkip
from tqf.core.models import Finding
from tqf.core.rule import Rule


def run(rule: Rule, body: str, attrs: str = "[Test]", class_attrs: str = "") -> list[Finding]:
    src = f"""
    namespace N;
    {class_attrs}
    public class C {{
        {attrs}
        public void T() {{
            {body}
        }}
    }}
    """
    tests = CSharpAdapter().parse_source(textwrap.dedent(src), "C.cs")
    return [f for t in tests for f in rule.check(t)]


# --- TQ001 -------------------------------------------------------------------------------


def test_tq001_flags_empty_and_assertion_free_tests() -> None:
    assert len(run(NoAssertion(), "var x = 1;")) == 1
    assert len(run(NoAssertion(), "Console.WriteLine(1);")) == 1


def test_tq001_accepts_the_supported_assertion_styles() -> None:
    styles = [
        "Assert.That(x, Is.EqualTo(1));",
        "Assert.AreEqual(1, x);",
        "Assert.Equal(1, x);",
        "NUnit.Framework.Assert.IsTrue(x > 0);",
        "CollectionAssert.AreEqual(a, b);",
        "Assert.Throws<ArgumentException>(() => F());",
        "await Assert.ThrowsAsync<ArgumentException>(() => F());",
        "x.Should().Be(1);",
        "x.ShouldBe(1);",
        "mock.Verify(m => m.Go(), Times.Once);",
        "sub.Received().Go();",
        "Assert.Multiple(() => { Assert.That(a, Is.EqualTo(1)); });",
    ]
    for style in styles:
        assert run(NoAssertion(), style) == [], style


def test_tq001_assert_ignore_is_a_skip_not_an_assertion() -> None:
    assert len(run(NoAssertion(), 'Assert.Ignore("later");')) == 1


def test_tq001_expression_bodied_method() -> None:
    src = "class C { [Fact] public void T() => Assert.True(x > 1); }"
    (test,) = CSharpAdapter().parse_source(src, "C.cs")
    assert NoAssertion().check(test) == []


# --- TQ002 -------------------------------------------------------------------------------


def test_tq002_constant_and_self_compare() -> None:
    cases = [
        "Assert.True(true);",
        "Assert.IsTrue(true);",
        "Assert.That(true);",
        "Assert.That(true, Is.True);",
        "Assert.False(false);",
        "Assert.Pass();",
        "Assert.AreEqual(x, x);",
        "Assert.Equal(a.B, a.B);",
        "Assert.That(x, Is.EqualTo(x));",
    ]
    for case in cases:
        assert len(run(TrivialAssertion(), case)) == 1, case


def test_tq002_meaningful_assertions_are_not_flagged() -> None:
    cases = ["Assert.True(x > 1);", "Assert.That(x, Is.EqualTo(1));", "Assert.AreEqual(1, x);"]
    for case in cases:
        assert run(TrivialAssertion(), case) == [], case


def test_tq002_not_null_only_when_sole_check() -> None:
    for alone in (
        "Assert.NotNull(x);",
        "Assert.IsNotNull(x);",
        "Assert.That(x, Is.Not.Null);",
        "x.Should().NotBeNull();",
        "x.ShouldNotBeNull();",
    ):
        assert len(run(TrivialAssertion(), alone)) == 1, alone
    assert run(TrivialAssertion(), "Assert.NotNull(x); Assert.AreEqual(1, x.Id);") == []
    assert run(TrivialAssertion(), "x.Should().NotBeNull(); x.Id.Should().Be(1);") == []


# --- TQ004 -------------------------------------------------------------------------------


def test_tq004_undocumented_attributes() -> None:
    bad = [
        "[Test, Ignore]",
        '[Test][Ignore("")]',
        "[Test][Explicit]",
        '[Fact(Skip = "")]',
        '[Fact(Skip = "   ")]',
        "[TestCase(1, Ignore = null)]",
    ]
    for attrs in bad:
        assert len(run(UndocumentedSkip(), "Assert.True(x);", attrs)) == 1, attrs


def test_tq004_documented_or_absent_skips_pass() -> None:
    good = [
        '[Test][Ignore("flaky upstream, TICKET-1")]',
        '[Test][Explicit("manual only")]',
        '[Fact(Skip = "needs network")]',
        "[Fact(Skip = Reasons.Network)]",  # a constant we cannot judge: trusted
        "[Fact]",
        "[Test]",
    ]
    for attrs in good:
        assert run(UndocumentedSkip(), "Assert.True(x);", attrs) == [], attrs


def test_tq004_class_level_ignore_applies_to_each_test() -> None:
    assert len(run(UndocumentedSkip(), "Assert.True(x);", class_attrs="[Ignore]")) == 1
    assert run(UndocumentedSkip(), "Assert.True(x);", class_attrs='[Ignore("why")]') == []


def test_tq004_skip_calls_in_body() -> None:
    assert len(run(UndocumentedSkip(), "Assert.Ignore();")) == 1
    assert len(run(UndocumentedSkip(), "Assert.Inconclusive();")) == 1
    assert run(UndocumentedSkip(), 'Assert.Ignore("no network");') == []

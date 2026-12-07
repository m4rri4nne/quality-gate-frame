from __future__ import annotations

import textwrap

from tqf.adapters.python import PytestAdapter
from tqf.analyzers.static.rules import (
    NoAssertion,
    TooManyAssertions,
    TrivialAssertion,
    UndocumentedSkip,
)
from tqf.core.engine import Engine
from tqf.core.models import Finding
from tqf.core.rule import Rule


def run(rule: Rule, source: str) -> list[Finding]:
    tests = PytestAdapter().parse_source(textwrap.dedent(source), "test_x.py")
    return [f for t in tests for f in rule.check(t)]


# --- TQ001 -------------------------------------------------------------------


def test_tq001_flags_test_without_assertion() -> None:
    findings = run(NoAssertion(), "def test_a():\n    x = 1\n")
    assert [f.rule_id for f in findings] == ["TQ001"]
    assert findings[0].severity == "error"
    assert findings[0].line == 1


def test_tq001_accepts_assert_statement() -> None:
    assert run(NoAssertion(), "def test_a():\n    assert 1 + 1 == 2\n") == []


def test_tq001_accepts_pytest_raises_and_mock_asserts_and_unittest() -> None:
    src = """
    import pytest
    def test_a():
        with pytest.raises(ValueError):
            int("x")
    def test_b(m):
        m.assert_called_once()
    class TestC:
        def test_c(self):
            self.assertEqual(1, 1)
    """
    assert run(NoAssertion(), src) == []


# --- TQ002 -------------------------------------------------------------------


def test_tq002_flags_assert_true_and_self_compare() -> None:
    src = """
    def test_a(x):
        assert True
        assert x == x
        assert x == 1
    """
    findings = run(TrivialAssertion(), src)
    assert [f.line for f in findings] == [3, 4]


def test_tq002_not_none_only_when_it_is_the_sole_check() -> None:
    alone = "def test_a(x):\n    assert x is not None\n"
    with_real_check = "def test_a(x):\n    assert x is not None\n    assert x.id == 3\n"
    assert len(run(TrivialAssertion(), alone)) == 1
    assert run(TrivialAssertion(), with_real_check) == []


def test_tq002_unittest_assert_true_constant() -> None:
    src = "class TestA:\n    def test_a(self):\n        self.assertTrue(True)\n"
    assert len(run(TrivialAssertion(), src)) == 1


# --- TQ004 -------------------------------------------------------------------


def test_tq004_flags_decorators_without_reason() -> None:
    src = """
    import pytest
    @pytest.mark.skip
    def test_a(): assert 1
    @pytest.mark.skip()
    def test_b(): assert 1
    @pytest.mark.xfail
    def test_c(): assert 1
    @pytest.mark.skipif(True, reason="  ")
    def test_d(): assert 1
    """
    assert len(run(UndocumentedSkip(), src)) == 4


def test_tq004_accepts_documented_skips() -> None:
    src = """
    import pytest
    @pytest.mark.skip(reason="flaky upstream, TICKET-1")
    def test_a(): assert 1
    @pytest.mark.skip("positional reason")
    def test_b(): assert 1
    @pytest.mark.xfail(reason="known bug")
    def test_c(): assert 1
    @pytest.mark.skipif(True, reason="windows only")
    def test_d(): assert 1
    @pytest.mark.skip(reason=WHY)
    def test_e(): assert 1
    """
    assert run(UndocumentedSkip(), src) == []


def test_tq004_class_level_marker_applies_to_each_method() -> None:
    src = """
    import pytest
    @pytest.mark.skip
    class TestA:
        def test_a(self): assert 1
        def test_b(self): assert 1
    """
    assert len(run(UndocumentedSkip(), src)) == 2


def test_tq004_skip_call_in_body_and_unittest() -> None:
    src = """
    import unittest, pytest
    def test_a():
        pytest.skip()
    def test_b():
        pytest.skip("no network")
    class TestC(unittest.TestCase):
        @unittest.skip
        def test_c(self): self.assertEqual(1, 1)
        @unittest.expectedFailure
        def test_d(self): self.assertEqual(1, 1)
    """
    findings = run(UndocumentedSkip(), src)
    assert sorted(f.test for f in findings) == ["TestC::test_c", "TestC::test_d", "test_a"]


# --- TQ005 -------------------------------------------------------------------


def test_tq005_flags_only_above_the_limit() -> None:
    at_limit = "def test_a(x):\n" + "    assert x == 1\n" * 10
    assert run(TooManyAssertions(), at_limit) == []
    findings = run(TooManyAssertions(), at_limit + "    assert x == 1\n")
    assert [(f.rule_id, f.severity, f.line) for f in findings] == [("TQ005", "info", 1)]


def test_tq005_is_loaded_by_the_engine() -> None:
    assert "TQ005" in [rule.id for rule in Engine().rules]

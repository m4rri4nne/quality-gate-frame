from __future__ import annotations

import textwrap
from pathlib import Path

from tqf.adapters.results import parse_results
from tqf.adapters.typescript import TypeScriptAdapter
from tqf.analyzers.static.rules import NoAssertion, TrivialAssertion, UndocumentedSkip
from tqf.core.context import RunContext
from tqf.core.engine import Engine
from tqf.core.models import Finding, TestCase
from tqf.core.rule import Rule

EXAMPLES = Path(__file__).parent.parent / "examples"


def parse(src: str, file: str = "e2e/a.spec.ts") -> list[TestCase]:
    return TypeScriptAdapter().parse_source(textwrap.dedent(src), file)


def names(src: str) -> list[str]:
    return [t.qualified_name for t in parse(src)]


# --- discovery ------------------------------------------------------------------------------


def test_playwright_describe_nesting_and_modifiers() -> None:
    src = """
    test('top', async () => {});
    test.describe('A', () => {
      test('one', async () => {});
      test.describe.serial('B', () => {
        test.only('two', async ({ page }) => {});
      });
      test.describe(() => { test('anonymous group', async () => {}); });
      test.describe.configure({ mode: 'serial' });
    });
    """
    assert names(src) == ["top", "A::one", "A › B::two", "A::anonymous group"]


def test_jest_vitest_mocha_styles_and_each() -> None:
    src = """
    describe('math', () => {
      it('adds', () => {});
      test('subtracts', function () {});
      it.each([[1], [2]])('doubles %s', (n) => {});
      test.each`a | b`('case $a', ({ a }) => {});
      xit('old', () => {});
    });
    """
    assert names(src) == [
        "math::adds",
        "math::subtracts",
        "math::doubles %s",
        "math::case $a",
        "math::old",
    ]


def test_hooks_helpers_and_lookalikes_are_not_tests() -> None:
    src = """
    test.beforeEach(async ({ page }) => { test('inside hook', async () => {}); });
    test.use({ locale: 'de' });
    const base = test.extend({});
    test('has step', async () => { await test.step('s', async () => {}); });
    it('no callback');
    test(someTitle, someFn);
    """
    assert names(src) == ["has step"]


def test_tests_in_loops_and_conditionals_are_found() -> None:
    src = """
    for (const role of ['a', 'b']) { test(`as ${role}`, async () => {}); }
    ['x'].forEach((n) => { it('n', () => {}); });
    if (process.env.CI) { test('ci', async () => {}); }
    """
    assert names(src) == ["as ${role}", "n", "ci"]


def test_lines_and_language() -> None:
    (t,) = parse("\n\ntest('t', async () => {\n  await x();\n});\n")
    assert (t.line, t.end_line, t.language, t.file) == (3, 5, "typescript", "e2e/a.spec.ts")


def test_tsx_files_parse() -> None:
    src = "it('renders', () => { const el = <div/>; expect(el).toBeDefined(); });"
    (t,) = TypeScriptAdapter().parse_source(src, "App.test.tsx")
    assert t.facts.assertions


def test_find_files(tmp_path: Path) -> None:
    for rel in (
        "e2e/a.spec.ts",
        "src/b.test.tsx",
        "src/__tests__/c.ts",
        "src/helper.ts",
        "src/types.d.ts",
        "node_modules/pkg/d.spec.ts",
        "playwright-report/e.spec.ts",
        "e2e/notes.txt",
    ):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("", encoding="utf-8")
    found = TypeScriptAdapter().find_files([tmp_path])
    assert sorted(p.name for p in found) == ["a.spec.ts", "b.test.tsx", "c.ts"]
    # a file named explicitly is always taken
    assert TypeScriptAdapter().find_files([tmp_path / "src/helper.ts"]) == [
        tmp_path / "src/helper.ts"
    ]


# --- facts and rules ------------------------------------------------------------------------


def check(rule: Rule, body: str) -> list[Finding]:
    src = "test('t', async ({ page }) => { BODY });".replace("BODY", body)
    return [f for t in parse(src) for f in rule.check(t)]


def test_tq001_flags_tests_without_assertions() -> None:
    assert len(check(NoAssertion(), "await page.goto('/');")) == 1
    assert len(check(NoAssertion(), "")) == 1
    assert len(check(NoAssertion(), "expect(page);")) == 1  # no matcher
    assert len(check(NoAssertion(), "expect.assertions(1);")) == 1


def test_tq001_accepts_the_supported_assertion_styles() -> None:
    styles = [
        "await expect(page).toHaveTitle(/x/);",
        "await expect.soft(page.locator('a')).toBeVisible();",
        "await expect.poll(() => f()).toBe(1);",
        "await expect(page.locator('a')).not.toBeVisible();",
        "await expect(p).resolves.toBe(1);",
        "expect(x).to.equal(1);",
        "expect(x).to.be.true;",
        "assert(x);",
        "assert.equal(x, 1);",
        "assert.strictEqual(x, 1);",
        "chai.assert.isTrue(x);",
        "sinon.assert.calledOnce(spy);",
    ]
    for body in styles:
        assert check(NoAssertion(), body) == [], body


def test_tq001_arrow_expression_bodies() -> None:
    src = "it('t', () => expect(1 + 1).toBe(2));"
    assert [f for t in parse(src) for f in NoAssertion().check(t)] == []


def test_tq002_trivial_assertions() -> None:
    constants = [
        "expect(true).toBe(true);",
        "expect(true).toBeTruthy();",
        "expect(false).toBeFalsy();",
        "expect(1).toEqual(1);",
        "assert.ok(true);",
        "assert(true);",
        "assert.equal(1, 1);",
    ]
    for body in constants:
        (finding,) = check(TrivialAssertion(), body)
        assert "constant" in finding.message, body
    for body in ["expect(x).toBe(x);", "assert.deepEqual(a.b, a.b);", "expect(x).toEqual(x);"]:
        (finding,) = check(TrivialAssertion(), body)
        assert "itself" in finding.message, body


def test_tq002_not_none_only_when_nothing_else_is_checked() -> None:
    assert len(check(TrivialAssertion(), "expect(x).toBeDefined();")) == 1
    assert len(check(TrivialAssertion(), "expect(x).not.toBeNull();")) == 1
    assert len(check(TrivialAssertion(), "assert.isNotNull(x);")) == 1
    assert check(TrivialAssertion(), "expect(x).toBeDefined(); expect(x.a).toBe(1);") == []


def test_tq002_meaningful_assertions_are_left_alone() -> None:
    for body in ["expect(f()).toBe(3);", "expect(true).toBe(x);", "expect(a).toEqual(b);"]:
        assert check(TrivialAssertion(), body) == [], body


def test_tq004_skip_markers() -> None:
    def skips(src: str) -> list[tuple[str, bool, bool]]:
        return [
            (s.marker, s.has_reason, s.can_have_reason) for t in parse(src) for s in t.facts.skips
        ]

    assert skips("test.skip('a', async () => {});") == [("test.skip", False, False)]
    assert skips("it.skip('a', () => {});") == [("it.skip", False, False)]
    assert skips("xit('a', () => {});") == [("xit", False, False)]
    assert skips("test.fixme('a', async () => {});") == [("test.fixme", False, False)]
    # conditional skips in the body carry a reason as the second argument
    body = "test('a', async ({ browserName }) => { %s });"
    assert skips(body % "test.skip(browserName === 'firefox', 'flaky on FF');") == [
        ("test.skip()", True, True)
    ]
    assert skips(body % "test.skip(browserName === 'firefox');") == [("test.skip()", False, True)]
    assert skips(body % "test.skip();") == [("test.skip()", False, True)]
    assert skips(body % "test.fixme(true, '');") == [("test.fixme()", False, True)]
    assert skips(body % "testInfo.skip(true, why);") == [("testInfo.skip()", True, True)]
    assert skips(body % "await page.goto('/');") == []


def test_describe_level_skips_apply_to_every_test_in_the_group() -> None:
    src = """
    test.describe.skip('A', () => { test('one', async () => {}); test('two', async () => {}); });
    describe('B', () => {
      test.skip(({ browserName }) => browserName === 'webkit', 'no webkit support');
      it('three', () => {});
    });
    xdescribe('C', () => { it('four', () => {}); });
    describe('D', () => { it('five', () => {}); });
    """
    got = {t.name: [(s.marker, s.has_reason) for s in t.facts.skips] for t in parse(src)}
    assert got == {
        "one": [("test.describe.skip", False)],
        "two": [("test.describe.skip", False)],
        "three": [("test.skip()", True)],
        "four": [("xdescribe", False)],
        "five": [],
    }


def test_tq004_reports_skips_that_cannot_carry_a_reason() -> None:
    findings = [f for t in parse("it.skip('a', () => {});") for f in UndocumentedSkip().check(t)]
    assert [f.rule_id for f in findings] == ["TQ004"]


# --- result -> test mapping -----------------------------------------------------------------


def lookup(
    results: list[tuple[str, str]], src: str, file: str = "e2e/login.spec.ts"
) -> list[str | None]:
    ctx = RunContext(parse(src, file))
    return [(t.qualified_name if (t := ctx.lookup(c, n)) else None) for c, n in results]


SRC = """
test.describe('login', () => {
  test('works', async () => {});
  test('fails (bad password)', async () => {});
});
test('top', async () => {});
"""


def test_lookup_playwright_junit_names() -> None:
    got = lookup(
        [
            ("login.spec.ts", "login › works"),
            ("[chromium] › login.spec.ts:4:7", "login › works"),
            ("e2e/login.spec.ts", "login › fails (bad password)"),
            ("login.spec.ts", "top"),
            ("login.spec.ts", "gone"),
            ("other.spec.ts", "top"),
        ],
        SRC,
    )
    assert got == ["login::works", "login::works", "login::fails (bad password)", "top", None, None]


def test_lookup_vitest_and_jest_junit_names() -> None:
    got = lookup(
        [
            ("tests/e2e/login.spec.ts", "login > works"),  # Vitest: file + ">" titles
            ("login works", "login works"),  # jest-junit defaults: no file at all
            ("top", "top"),
        ],
        SRC,
    )
    assert got == ["login::works", "login::works", "top"]


def test_lookup_title_only_is_ambiguous_across_files() -> None:
    a = parse("test('same', async () => {});", "a.spec.ts")
    b = parse("test('same', async () => {});", "b.spec.ts")
    ctx = RunContext(a + b)
    assert ctx.lookup("same", "same") is None
    assert ctx.lookup("a.spec.ts", "same") is not None


def test_typescript_does_not_disturb_other_languages() -> None:
    py = Engine().analyze([EXAMPLES / "bad_tests"])
    assert py.tests and all(t.language == "python" for t in py.tests)


# --- engine end to end ----------------------------------------------------------------------


def test_engine_discovers_example_typescript_tests() -> None:
    report = Engine().analyze([EXAMPLES / "typescript_tests"])
    assert sorted(t.qualified_name for t in report.tests) == [
        "cart::adds an item",
        "cart::firefox only",
        "cart::is always fine",
        "cart::legacy checkout",
        "cart::opens the cart",
        "price::doubles %s",
        "price::is defined",
        "price::sums",
    ]
    got = {(f.rule_id, f.test) for f in report.findings}
    assert got == {
        ("TQ001", "cart::opens the cart"),
        ("TQ002", "cart::is always fine"),
        ("TQ002", "price::is defined"),
        ("TQ004", "cart::legacy checkout"),
        ("TQ004", "cart::firefox only"),
    }


PLAYWRIGHT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites id="" name="" tests="3" failures="0" skipped="1" errors="0" time="9.5">
<testsuite name="cart.spec.ts" timestamp="{ts}" hostname="chromium" tests="3" failures="0"
 skipped="1" errors="0" time="9.5">
<testcase name="cart › adds an item" classname="cart.spec.ts" time="{slow}"></testcase>
<testcase name="cart › opens the cart" classname="cart.spec.ts" time="0.2"></testcase>
<testcase name="cart › legacy checkout" classname="cart.spec.ts" time="0"><skipped/></testcase>
</testsuite>
</testsuites>
"""


def test_engine_dynamic_analysis_on_playwright_junit(tmp_path: Path) -> None:
    for i, slow in enumerate(["1.0", "1.1", "0.9", "1.0", "9.0"], start=1):
        xml = PLAYWRIGHT_XML.format(ts=f"2026-01-0{i}T10:00:00.000Z", slow=slow)
        (tmp_path / f"junit-{i}.xml").write_text(xml, encoding="utf-8")
    run = parse_results(tmp_path / "junit-1.xml")
    assert [r.outcome for r in run.results] == ["passed", "passed", "skipped"]
    report = Engine().analyze(
        [EXAMPLES / "typescript_tests"], junit=[str(tmp_path / "junit-*.xml")]
    )
    dynamic = {(f.rule_id, f.test) for f in report.findings if f.source != "static"}
    assert ("TQ101", "cart::adds an item") in dynamic
    assert ("TQ102", "cart::adds an item") in dynamic

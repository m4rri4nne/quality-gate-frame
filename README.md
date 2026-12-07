# TQF - Test Quality Framework

Analyzes the quality of the tests themselves (static rules today; dynamic signals and an LLM judge later).

## Development

```bash
uv sync                      # create .venv and install everything
uv run tqf analyze examples/bad_tests
uv run tqf rules
uv run pytest
uv run ruff check . && uv run mypy
```

## Status

Phase 1 (core): pytest/unittest discovery via `ast`, rules TQ001 (no assertion), TQ002 (trivial assertion),
TQ004 (skip/xfail without reason), console reporter. `examples/bad_tests` is the demo target.

## Dynamic analysis (after the test run)

TQF never runs your tests. Run them as usual with `pytest --junitxml=reports/junit-<run>.xml`, then
analyze the artifacts in a separate, non-blocking step; older files act as history:

```bash
uv run tqf analyze tests --junit "reports/junit-*.xml" --slow-test 1.0 --suite-budget 600
uv run tqf analyze examples/bad_tests --junit "examples/reports/junit-*.xml"   # demo
```

`DurationAnalyzer`: TQ101 (slow test), TQ102 (regression vs. the test's own median), and the
`suite_duration` metric checked against the 10-minute DORA budget.

`DataConstraintAnalyzer`: TQ110 flags tests skipped/errored because test data is missing (matched on
the JUnit message against configurable regexes) and reports `self_sufficient_tests_pct` against
`--min-self-sufficient` (default 90). It is the DORA "test data doesn't constrain the tests" metric.

Tests that failed or errored in the latest run are listed under "Failed tests", with the first lines
of their message.

### Result formats

`--junit` auto-detects the format from the root element: JUnit XML (pytest, JUnit loggers), NUnit 3
(`TestResult.xml`) and xUnit.net v2 (`-xml`). NUnit 2 and xUnit v3 are reported as unsupported.

### C# support

`tqf analyze` also discovers C# tests (`*.cs`, via tree-sitter): NUnit (`[Test]`, `[TestCase]`),
xUnit (`[Fact]`, `[Theory]`) and MSTest (`[TestMethod]`). Results map by `Namespace.Class` + method,
so the dynamic analyzers (TQ101, TQ102, TQ110) work on .NET result files:

```bash
uv run tqf analyze examples/csharp_tests --junit "examples/reports_dotnet/TestResult-*.xml"
```

Static rules are shared across languages: each adapter extracts neutral `TestFacts` (assertions and
skip markers) from its syntax tree, and TQ001/TQ002/TQ004 read only those facts. C# understands
NUnit/xUnit/MSTest `Assert.*`, FluentAssertions, Shouldly and mock `Verify`/`Received`; a test using
another assertion library looks assertion-free, so extend the sets in
`src/tqf/adapters/csharp/facts.py`. Tests inherited from a base class are not mapped.

### TypeScript support (Playwright, Jest, Vitest, Mocha)

`tqf analyze` also discovers TypeScript tests (`*.spec.ts`, `*.test.ts`, `.tsx/.mts/.cts`, or anything
under `__tests__/`; a file named explicitly is always read) via tree-sitter. It understands
`test` / `it` / `describe`, `test.describe(.serial/.parallel)`, `.only/.skip/.fixme/.fail`, `.each`,
`xit`/`xtest`/`xdescribe`, and tests declared in loops. Hooks, `test.use`, `test.extend` and
`test.step` are ignored. A test is identified by file + title path (`describe › test`).

Results map from Playwright's JUnit reporter (`classname` = file, `name` = `describe › test`), Vitest's
(`describe > test`) and jest-junit's defaults (title only; ambiguous titles are ignored):

```bash
npx playwright test --reporter=junit          # PLAYWRIGHT_JUNIT_OUTPUT_FILE=reports/junit-1.xml
uv run tqf analyze examples/typescript_tests --junit "reports/junit-*.xml"
```

Facts: `expect(...)` chains (incl. `expect.soft`/`expect.poll`, chai) and `assert`/`assert.*` count as
assertions; skips are `it.skip`, `test.fixme('t', fn)`, `describe.skip`, and Playwright's in-test or
in-describe `test.skip(cond, 'reason')`. Limits: assertions inside helper functions / page objects are
not seen, and tests with runtime-built titles (`${x}`, `%s`) cannot be matched to results. JavaScript
files are not discovered. Extend the sets in `src/tqf/adapters/typescript/facts.py` for other libraries.

## DORA report (optional, in the pipeline)

In GitHub Actions, use **Run workflow** and check **Run the DORA report**. `scripts/dora_report.py`
writes to the log and to the run summary:

- test automation, per suite: duration, self-sufficient tests and failed tests;
- delivery, last 30 days, **approximated** from pushes to the default branch (there are no real
  deployments): a successful pipeline counts as a deployment and a failed one as a failed change.
  Failing tests do not fail this pipeline, so they do not count towards the change failure rate.

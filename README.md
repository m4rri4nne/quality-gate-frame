<div align="center">

# 🧪✨ TQF - Test Quality Framework ✨🧪

**Who tests the tests? 🐣 TQF does!**

Analyzes the quality of the tests themselves<br>
(static rules and dynamic signals today, an LLM judge later 🤖)

[![Test quality](https://github.com/m4rri4nne/quality-gate-frame/actions/workflows/test-quality.yml/badge.svg)](https://github.com/m4rri4nne/quality-gate-frame/actions/workflows/test-quality.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-ffb6c1)

🐍 Python  •  🔷 C#  •  🟦 TypeScript

[🚀 Quick start](#-quick-start) •
[🔍 Rules](#-what-tqf-looks-for) •
[⏱️ Test results](#️-analyzing-test-results) •
[🌍 Languages](#-languages) •
[📊 DORA](#-dora-metrics-optional) •
[🤖 Pipeline](#-pipeline) •
[🛠️ Development](#️-development)

</div>

---

## 🚀 Quick start

```bash
uv sync                                  # create .venv and install everything
uv run tqf analyze examples/bad_tests    # try it on the demo tests
uv run tqf rules                         # list the static rules
```

> 💡 TQF **never runs your tests**. It reads the test code and, optionally, the result files.

---

## 🔍 What TQF looks for

| Rule | What it catches | Needs results? |
|---|---|:---:|
| 🙈 **TQ001** | Test with no assertion | no |
| 🪞 **TQ002** | Trivial assertion (`assert True`, `x == x`, only "not null") | no |
| 🤐 **TQ004** | Skip / xfail without a reason | no |
| 📚 **TQ005** | More than 10 assertions in one test | no |
| 🐢 **TQ101** | Slow test | yes |
| 📉 **TQ102** | Test slower than its own median | yes |
| 🧩 **TQ110** | Test skipped or errored because test data is missing | yes |

---

## ⏱️ Analyzing test results

Run your tests as usual, then analyze the result files in a separate, non-blocking step.
Older files act as history. 🕰️

```bash
pytest --junitxml=reports/junit-1.xml
uv run tqf analyze tests --junit "reports/junit-*.xml" --slow-test 1.0 --suite-budget 600

# 🎀 demo
uv run tqf analyze examples/bad_tests --junit "examples/reports/junit-*.xml"
```

Add `--max-slow-tests N` to set a limit for the `slow_tests` metric (no limit by default).

### 📋 What you get

- **Duration:** TQ101, TQ102 and the `suite_duration` metric, checked against the 10-minute DORA budget.
- **Test data:** TQ110 (matched on the result message against configurable regexes) and
  `self_sufficient_tests_pct`, checked against `--min-self-sufficient` (default 90). It is the DORA
  "test data doesn't constrain the tests" metric.
- **Failed tests:** tests that failed or errored in the latest run, with the first lines of their message.

### 📦 Result formats

`--junit` auto-detects the format from the root element:

| Format | Supported |
|---|:---:|
| JUnit XML (pytest, JUnit loggers) | ✅ |
| NUnit 3 (`TestResult.xml`) | ✅ |
| xUnit.net v2 (`-xml`) | ✅ |
| NUnit 2, xUnit v3 | ❌ reported as unsupported |

---

## 🌍 Languages

Static rules are shared across languages: each adapter extracts neutral `TestFacts` (assertions and
skip markers) from its syntax tree, and TQ001/TQ002/TQ004/TQ005 read only those facts. 💞

### 🐍 Python

pytest and unittest tests, discovered via `ast`.

### 🔷 C#

NUnit (`[Test]`, `[TestCase]`), xUnit (`[Fact]`, `[Theory]`) and MSTest (`[TestMethod]`), discovered
in `*.cs` files via tree-sitter. Results map by `Namespace.Class` + method.

```bash
uv run tqf analyze examples/csharp_tests --junit "examples/reports_dotnet/TestResult-*.xml"
```

<details>
<summary>🔎 Assertions understood and limits</summary>

- NUnit/xUnit/MSTest `Assert.*`, FluentAssertions, Shouldly and mock `Verify`/`Received`.
- A test using another assertion library looks assertion-free: extend the sets in
  `src/tqf/adapters/csharp/facts.py`.
- Tests inherited from a base class are not mapped.

</details>

### 🟦 TypeScript (Playwright, Jest, Vitest, Mocha)

Discovered via tree-sitter in `*.spec.ts`, `*.test.ts`, `.tsx/.mts/.cts`, or anything under
`__tests__/` (a file named explicitly is always read). A test is identified by file + title path
(`describe › test`).

```bash
npx playwright test --reporter=junit          # PLAYWRIGHT_JUNIT_OUTPUT_FILE=reports/junit-1.xml
uv run tqf analyze examples/typescript_tests --junit "reports/junit-*.xml"
```

<details>
<summary>🔎 Syntax understood, result mapping and limits</summary>

**Syntax:** `test` / `it` / `describe`, `test.describe(.serial/.parallel)`, `.only/.skip/.fixme/.fail`,
`.each`, `xit`/`xtest`/`xdescribe`, and tests declared in loops. Hooks, `test.use`, `test.extend` and
`test.step` are ignored.

**Results** map from:

- Playwright's JUnit reporter (`classname` = file, `name` = `describe › test`)
- Vitest's (`describe > test`)
- jest-junit's defaults (title only; ambiguous titles are ignored)

**Assertions:** `expect(...)` chains (incl. `expect.soft`/`expect.poll`, chai) and `assert`/`assert.*`.

**Skips:** `it.skip`, `test.fixme('t', fn)`, `describe.skip`, and Playwright's in-test or in-describe
`test.skip(cond, 'reason')`.

**Limits:** assertions inside helper functions / page objects are not seen, tests with runtime-built
titles (`${x}`, `%s`) cannot be matched to results, and JavaScript files are not discovered. Extend
the sets in `src/tqf/adapters/typescript/facts.py` for other libraries.

</details>

---

## 📊 DORA metrics (optional)

Add `--dora` (off by default) to get an extra DORA table in the report:

```bash
uv run tqf analyze <tests> --junit "<results>" --dora    # needs the GitHub Actions environment
```

In GitHub Actions, use **Run workflow** and check **Show DORA metrics in the analysis**. 🌟

> ⚠️ The numbers cover the last 30 days and are **approximated** from pushes to the default branch
> (there are no real deployments): a successful workflow counts as a deployment and a failed one as a
> failed change. Failing tests do not fail this pipeline, so they do not count towards the change
> failure rate.

---

## 🧠 Agent review (optional)

A [Strands](https://strandsagents.com) agent reads the findings, says whether each one makes sense
(`valid`, `false_positive`, `unsure`) and suggests a fix.

```bash
uv sync --extra agent
uv run tqf analyze examples/bad_tests --agent
```

It uses Gemini (`gemini-3.8-flash`; change it with `--agent-model`). Put your key in a `.env` file
in the folder you run `tqf` from (it is git-ignored), or export it:

```bash
GEMINI_API_KEY=your-key
```

> ⚠️ `--agent` sends test files, and any project source file the agent opens, to Google.
> It costs money per file with findings. The verdicts are advisory and never change the findings.

---

## 🤖 Pipeline

[`test-quality.yml`](.github/workflows/test-quality.yml) runs on pushes to `master`, on pull requests
and manually:

1. 🧪 The example tests run in parallel: Python, C# and TypeScript.
2. 🔍 TQF analyzes each suite in its own parallel job and prints the report in the log.

> 🌸 Some examples fail **on purpose**, so you can see TQF in action. Those failures do not break the
> pipeline.

---

## 🛠️ Development

```bash
uv run pytest
uv run ruff check . && uv run mypy
```

---

<div align="center">

Made with 💖 for happier test suites

</div>

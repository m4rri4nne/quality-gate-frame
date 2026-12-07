"""Core data contracts shared by every layer (static, dynamic, agent)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

Severity = Literal["info", "warn", "error"]

# Default penalty (points off a 0-100 score) per severity. Scoring itself is Phase 2.
SEVERITY_PENALTY: dict[str, float] = {"info": 2.0, "warn": 8.0, "error": 20.0}
SEVERITY_ORDER: dict[str, int] = {"info": 0, "warn": 1, "error": 2}


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: Severity
    file: str
    line: int
    test: str
    message: str
    penalty: float = 0.0
    source: str = "static"  # static | flaky | mutation | agent


AssertionKind = Literal["constant", "self_compare", "not_none", "other"]


@dataclass(frozen=True)
class AssertionInfo:
    """An assertion-like construct found in a test body."""

    line: int
    kind: AssertionKind  # constant: always true; self_compare: x == x; not_none: only `!= null`


@dataclass(frozen=True)
class SkipInfo:
    """A skip / expected-failure marker (decorator, attribute or call in the body)."""

    line: int
    marker: str  # display text, e.g. "@pytest.mark.skip", "[Ignore]", "Assert.Ignore()"
    has_reason: bool
    can_have_reason: bool = True  # False for markers that have no way to carry one


@dataclass
class TestFacts:
    """Language-neutral description of a test, filled by the adapter's extractor.

    Rules read only this, so one rule works for every language.
    """

    __test__ = False

    assertions: list[AssertionInfo] = field(default_factory=list)
    skips: list[SkipInfo] = field(default_factory=list)


@dataclass
class TestCase:
    """A single test discovered by an adapter (any language).

    `node` / `class_node` are the language's own syntax nodes (`ast` for Python, tree-sitter for
    C#); only the adapter's extractor looks at them. Rules use `facts`.
    """

    __test__ = False  # keep pytest from trying to collect this class

    name: str
    file: str
    line: int
    end_line: int
    node: Any
    class_node: Any = None
    class_name: str | None = None  # nested classes joined with "."
    namespace: str | None = None  # C# only
    language: str = "python"
    facts: TestFacts = field(default_factory=TestFacts)

    @property
    def qualified_name(self) -> str:
        return f"{self.class_name}::{self.name}" if self.class_name else self.name


Outcome = Literal["passed", "failed", "error", "skipped"]


@dataclass(frozen=True)
class RunResult:
    """One `<testcase>` from a JUnit XML file (a single execution of a test)."""

    classname: str
    name: str
    outcome: Outcome
    duration: float  # seconds
    message: str = ""  # reason/error text of a skipped, failed or errored result


@dataclass(frozen=True)
class Run:
    """One test-suite execution, i.e. one JUnit XML file."""

    source: str
    timestamp: datetime
    results: tuple[RunResult, ...]

    @property
    def duration(self) -> float:
        """Sum of per-test times (not wall-clock: parallel runs make this larger)."""
        return sum(r.duration for r in self.results)


@dataclass(frozen=True)
class Metric:
    """A suite-level measurement (as opposed to a per-test Finding)."""

    name: str
    value: float
    unit: str = ""
    threshold: float | None = None
    direction: Literal["max", "min"] = "max"  # "max": value <= threshold; "min": value >= threshold

    @property
    def ok(self) -> bool | None:
        if self.threshold is None:
            return None
        return (
            self.value <= self.threshold
            if self.direction == "max"
            else self.value >= self.threshold
        )


@dataclass
class AnalysisResult:
    findings: list[Finding] = field(default_factory=list)
    metrics: list[Metric] = field(default_factory=list)


@dataclass(frozen=True)
class Failure:
    """A test that failed or errored in the latest run."""

    test: str
    outcome: Outcome  # "failed" or "error"
    message: str = ""
    file: str | None = None  # None: the result matches no discovered test
    line: int | None = None


@dataclass(frozen=True)
class AgentReview:
    """The agent's opinion on one finding. Advisory: the finding itself is unchanged."""

    finding: Finding
    verdict: Literal["valid", "false_positive", "unsure"]
    reason: str
    suggestion: str = ""


@dataclass
class Report:
    tests: list[TestCase] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    metrics: list[Metric] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # files that could not be parsed
    notes: list[str] = field(default_factory=list)  # non-fatal remarks (orphan results, ...)
    failures: list[Failure] = field(default_factory=list)
    dora: list[Metric] = field(default_factory=list)  # only with `--dora`
    reviews: list[AgentReview] = field(default_factory=list)  # only with `--agent`

    def count(self, severity: Severity) -> int:
        return sum(1 for f in self.findings if f.severity == severity)

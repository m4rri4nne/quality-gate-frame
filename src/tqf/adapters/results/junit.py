"""JUnit XML (what `pytest --junitxml` and most JUnit loggers write) -> `Run`."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

from tqf.adapters._xml import clean_message, file_mtime, parse_timestamp, to_float
from tqf.core.models import Outcome, Run, RunResult

_CHILD_OUTCOMES: tuple[tuple[str, Outcome], ...] = (
    ("failure", "failed"),
    ("error", "error"),
    ("skipped", "skipped"),
)


def _outcome_and_message(case: ET.Element) -> tuple[Outcome, str]:
    for tag, outcome in _CHILD_OUTCOMES:
        child = case.find(tag)
        if child is not None:
            return outcome, clean_message(child.get("message") or child.text)
    return "passed", ""


def from_root(root: ET.Element, path: Path) -> Run:
    """The run timestamp is the earliest `<testsuite timestamp>`, falling back to the file mtime."""
    mtime = file_mtime(path)
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    stamps = [parse_timestamp(s.get("timestamp"), mtime) for s in suites if s.get("timestamp")]
    results: list[RunResult] = []
    for case in root.iter("testcase"):
        outcome, message = _outcome_and_message(case)
        results.append(
            RunResult(
                classname=case.get("classname", ""),
                name=case.get("name", ""),
                outcome=outcome,
                duration=to_float(case.get("time")),
                message=message,
            )
        )
    return Run(source=path.as_posix(), timestamp=min(stamps, default=mtime), results=tuple(results))


def parse_junit(path: Path) -> Run:
    """Raises ET.ParseError / OSError on unreadable input."""
    return from_root(ET.parse(path).getroot(), path)  # noqa: S314 - the user's own CI artifacts

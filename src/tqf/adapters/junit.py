"""Reads JUnit XML files (what `pytest --junitxml` writes) into `Run` objects."""

from __future__ import annotations

import glob
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from tqf.core.models import Outcome, Run, RunResult


def _outcome(case: ET.Element) -> Outcome:
    if case.find("failure") is not None:
        return "failed"
    if case.find("error") is not None:
        return "error"
    if case.find("skipped") is not None:
        return "skipped"
    return "passed"


def _parse_timestamp(value: str | None, fallback: datetime) -> datetime:
    if value:
        try:
            ts = datetime.fromisoformat(value)
        except ValueError:
            return fallback
        return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return fallback


def _float(value: str | None) -> float:
    try:
        return float(value) if value else 0.0
    except ValueError:
        return 0.0


def parse_junit(path: Path) -> Run:
    """Parse one JUnit file. Raises ET.ParseError / OSError on unreadable input.

    The run timestamp is the earliest `<testsuite timestamp>`, falling back to the file mtime.
    """
    root = ET.parse(path).getroot()  # noqa: S314 - CI artifacts of the user's own project
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)

    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    stamps = [_parse_timestamp(s.get("timestamp"), mtime) for s in suites if s.get("timestamp")]
    results = tuple(
        RunResult(
            classname=case.get("classname", ""),
            name=case.get("name", ""),
            outcome=_outcome(case),
            duration=_float(case.get("time")),
        )
        for case in root.iter("testcase")
    )
    return Run(source=path.as_posix(), timestamp=min(stamps, default=mtime), results=results)


def load_runs(patterns: list[str]) -> tuple[list[Run], list[str]]:
    """Expand glob patterns and parse every match. Returns (runs oldest-first, error messages)."""
    paths = sorted({Path(p) for pat in patterns for p in glob.glob(pat, recursive=True)})
    runs: list[Run] = []
    errors: list[str] = []
    for path in paths:
        try:
            runs.append(parse_junit(path))
        except (ET.ParseError, OSError) as exc:
            errors.append(f"{path.as_posix()}: {exc}")
    runs.sort(key=lambda r: r.timestamp)
    return runs, errors

"""Loads test-result files of any supported format into `Run` objects."""

from __future__ import annotations

import glob
from pathlib import Path
from xml.etree import ElementTree as ET

from tqf.adapters.csharp import nunit, xunit
from tqf.adapters.results import junit
from tqf.core.models import Run

_FORMATS = {
    "testsuites": junit.from_root,
    "testsuite": junit.from_root,
    "test-run": nunit.from_root,  # NUnit 3
    "assemblies": xunit.from_root,  # xUnit.net v2
    "assembly": xunit.from_root,
}


def parse_results(path: Path) -> Run:
    """Detect the format from the root element and parse.

    Raises ET.ParseError / OSError for unreadable files and ValueError for unsupported formats.
    """
    root = ET.parse(path).getroot()  # noqa: S314 - the user's own CI artifacts
    parser = _FORMATS.get(root.tag)
    if parser is None:
        hint = " (NUnit 2 is not supported; use NUnit 3)" if root.tag == "test-results" else ""
        raise ValueError(f"unsupported test result format: root element <{root.tag}>{hint}")
    return parser(root, path)


def load_runs(patterns: list[str]) -> tuple[list[Run], list[str]]:
    """Expand glob patterns and parse every match. Returns (runs oldest-first, error messages)."""
    paths = sorted({Path(p) for pat in patterns for p in glob.glob(pat, recursive=True)})
    runs: list[Run] = []
    errors: list[str] = []
    for path in paths:
        try:
            runs.append(parse_results(path))
        except (ET.ParseError, OSError, ValueError) as exc:
            errors.append(f"{path.as_posix()}: {exc}")
    runs.sort(key=lambda r: r.timestamp)
    return runs, errors

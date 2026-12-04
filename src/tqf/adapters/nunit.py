"""NUnit 3 native XML (`TestResult.xml`, root `<test-run>`) -> `Run`.

Each `<test-case>` carries `classname` (Namespace.Class), `name` (method plus arguments, e.g.
`Add(1,2)`), `result` (Passed/Failed/Skipped/Inconclusive/Warning), an optional `label`
(Error, Invalid, Ignored, ...) and `duration` in seconds. Failure text lives in
`<failure><message>`, skip/ignore text in `<reason><message>`.
"""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

from tqf.adapters._xml import child_text, file_mtime, parse_timestamp, to_float
from tqf.core.models import Outcome, Run, RunResult


def _outcome(result: str, label: str) -> Outcome:
    result = result.lower()
    if result == "failed":
        return "error" if label.lower() in ("error", "invalid", "cancelled") else "failed"
    if result in ("skipped", "inconclusive"):
        return "skipped"
    return "passed"  # Passed, Warning


def from_root(root: ET.Element, path: Path) -> Run:
    timestamp = parse_timestamp(root.get("start-time"), file_mtime(path))
    results: list[RunResult] = []
    for case in root.iter("test-case"):
        outcome = _outcome(case.get("result", ""), case.get("label", ""))
        message = ""
        if outcome != "passed":
            message = child_text(case.find("failure"), "message") or child_text(
                case.find("reason"), "message"
            )
        results.append(
            RunResult(
                classname=case.get("classname", ""),
                name=case.get("name", ""),
                outcome=outcome,
                duration=to_float(case.get("duration")),
                message=message,
            )
        )
    return Run(source=path.as_posix(), timestamp=timestamp, results=tuple(results))

"""xUnit.net v2 native XML (`-xml` output, root `<assemblies>`/`<assembly>`) -> `Run`.

Each `<test>` has `type` (Namespace.Class), `method`, `name` (`Namespace.Class.Method(args)`),
`result` (Pass/Fail/Skip/NotRun) and `time` in seconds. Failure text is in
`<failure><message>`, the skip reason in `<reason>`.
"""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

from tqf.adapters._xml import child_text, clean_message, file_mtime, parse_timestamp, to_float
from tqf.core.models import Outcome, Run, RunResult


def _outcome(result: str) -> Outcome:
    result = result.lower()
    if result == "fail":
        return "failed"
    if result in ("skip", "notrun"):
        return "skipped"
    return "passed"


def _short_name(name: str, type_: str, method: str) -> str:
    """`Ns.Class.Method(a: 1)` -> `Method(a: 1)`; falls back to the method attribute."""
    if type_ and name.startswith(type_ + "."):
        return name[len(type_) + 1 :]
    return name if name else method


def from_root(root: ET.Element, path: Path) -> Run:
    mtime = file_mtime(path)
    stamps = []
    for assembly in [root] if root.tag == "assembly" else list(root.iter("assembly")):
        date, time = assembly.get("run-date"), assembly.get("run-time")
        if date and time:
            stamps.append(parse_timestamp(f"{date}T{time}", mtime))

    results: list[RunResult] = []
    for test in root.iter("test"):
        outcome = _outcome(test.get("result", ""))
        message = ""
        if outcome == "failed":
            message = child_text(test.find("failure"), "message")
        elif outcome == "skipped":
            reason = test.find("reason")
            message = clean_message(reason.text if reason is not None else "")
        type_ = test.get("type", "")
        results.append(
            RunResult(
                classname=type_,
                name=_short_name(test.get("name", ""), type_, test.get("method", "")),
                outcome=outcome,
                duration=to_float(test.get("time")),
                message=message,
            )
        )
    return Run(source=path.as_posix(), timestamp=min(stamps, default=mtime), results=tuple(results))

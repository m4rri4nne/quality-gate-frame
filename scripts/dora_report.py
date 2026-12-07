"""Optional DORA report for the pipeline: test automation metrics and delivery proxies.

The delivery numbers are approximations. This repository has no deployments, so a push to the
main branch whose pipeline succeeds counts as one, and a failed pipeline as a failed change.

Usage: python scripts/dora_report.py [reports-dir]
Delivery metrics need GITHUB_REPOSITORY and GITHUB_TOKEN. Output is Markdown, also appended to
GITHUB_STEP_SUMMARY when set.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from tqf.core.engine import Engine

WINDOW_DAYS = 30
WORKFLOW = "test-quality.yml"
SUITES = [  # name, tests, result file
    ("Python", "examples/bad_tests", "junit-python.xml"),
    ("C#", "examples/csharp_tests", "junit-dotnet.xml"),
    ("Vitest", "examples/typescript_tests/price.test.ts", "junit-vitest.xml"),
    ("Playwright", "examples/typescript_tests/cart.spec.ts", "junit-playwright.xml"),
]


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _duration(seconds: float) -> str:
    if seconds < 3600:
        return f"{seconds / 60:.1f} min"
    return f"{seconds / 3600:.1f} h"


def test_metrics(reports: Path) -> list[str]:
    lines = [
        "## Test automation",
        "",
        "| Suite | Duration (limit 600 s) | Self-sufficient (min 90%) | Failed tests |",
        "|---|---|---|---|",
    ]
    for name, tests, result in SUITES:
        report = Engine().analyze([Path(tests)], junit=[str(reports / result)])
        metrics = {m.name: m for m in report.metrics}
        if not metrics:
            lines.append(f"| {name} | no results | - | - |")
            continue
        cells = []
        for key, unit in (("suite_duration", " s"), ("self_sufficient_tests_pct", "%")):
            metric = metrics[key]
            cells.append(f"{metric.value:g}{unit} {'✅' if metric.ok else '❌'}")
        lines.append(f"| {name} | {cells[0]} | {cells[1]} | {len(report.failures)} |")
    return lines


def delivery_metrics(runs: list[dict[str, Any]], now: datetime) -> list[str]:
    """`runs`: workflow runs of pushes to the main branch, as returned by the GitHub API."""
    since = now - timedelta(days=WINDOW_DAYS)
    done = sorted(
        (
            r
            for r in runs
            if r["conclusion"] in ("success", "failure") and _time(r["created_at"]) >= since
        ),
        key=lambda r: _time(r["created_at"]),
    )
    title = f"## Delivery (approximation, last {WINDOW_DAYS} days)"
    if not done:
        return [title, "", "No finished pipeline runs in this period."]

    lead_times: list[float] = []
    recoveries: list[float] = []
    broken_since: datetime | None = None
    for run in done:
        end = _time(run["updated_at"])
        if run["conclusion"] == "failure":
            broken_since = broken_since or end
            continue
        lead_times.append((end - _time(run["head_commit"]["timestamp"])).total_seconds())
        if broken_since:
            recoveries.append((end - broken_since).total_seconds())
            broken_since = None

    successes = len(lead_times)
    failures = len(done) - successes
    rows = [
        (
            "Deployment frequency",
            f"{successes / (WINDOW_DAYS / 7):.1f} per week ({successes} successful pushes)",
        ),
        ("Lead time for changes", _duration(median(lead_times)) if lead_times else "-"),
        ("Change failure rate", f"{100 * failures / len(done):.0f}% ({failures} of {len(done)})"),
        ("Time to restore", _duration(median(recoveries)) if recoveries else "no recovery yet"),
    ]
    return [title, "", "| Metric | Value |", "|---|---|", *(f"| {k} | {v} |" for k, v in rows)]


def fetch_runs(repository: str, token: str) -> list[dict[str, Any]]:
    """The 100 most recent runs, enough for a project of this size."""
    branch = os.environ.get("DORA_BRANCH", "master")
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repository}/actions/workflows/{WORKFLOW}/runs"
        f"?branch={branch}&event=push&per_page=100",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        runs: list[dict[str, Any]] = json.load(response)["workflow_runs"]
    return runs


def main() -> None:
    reports = Path(sys.argv[1] if len(sys.argv) > 1 else "reports")
    lines = [*test_metrics(reports), ""]
    repository, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if repository and token:
        try:
            lines += delivery_metrics(fetch_runs(repository, token), datetime.now(UTC))
        except urllib.error.URLError as exc:
            lines += ["## Delivery", "", f"Could not read the pipeline history: {exc}"]
    else:
        lines += ["## Delivery", "", "Skipped: GITHUB_REPOSITORY / GITHUB_TOKEN not set."]

    text = "\n".join(lines) + "\n"
    sys.stdout.buffer.write(text.encode("utf-8"))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write(text)


if __name__ == "__main__":
    main()

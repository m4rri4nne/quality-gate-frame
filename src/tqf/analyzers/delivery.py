"""DORA delivery metrics (`--dora`), approximated from the GitHub Actions history.

There are no real deployments to read, so a push to the default branch whose workflow succeeds
counts as one, and a failed workflow as a failed change.
"""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any

from tqf.core.models import Metric

WINDOW_DAYS = 30


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def delivery_metrics(runs: list[dict[str, Any]], now: datetime) -> list[Metric]:
    """`runs`: workflow runs of pushes to the default branch, as returned by the GitHub API."""
    since = now - timedelta(days=WINDOW_DAYS)
    done = sorted(
        (
            r
            for r in runs
            if r["conclusion"] in ("success", "failure") and _time(r["created_at"]) >= since
        ),
        key=lambda r: _time(r["created_at"]),
    )
    if not done:
        return []

    lead_times: list[float] = []  # hours
    recoveries: list[float] = []  # hours
    broken_since: datetime | None = None
    for run in done:
        end = _time(run["updated_at"])
        if run["conclusion"] == "failure":
            broken_since = broken_since or end
            continue
        lead_times.append((end - _time(run["head_commit"]["timestamp"])).total_seconds() / 3600)
        if broken_since:
            recoveries.append((end - broken_since).total_seconds() / 3600)
            broken_since = None

    failure_rate = 100 * (len(done) - len(lead_times)) / len(done)
    metrics = [
        Metric("deployment_frequency", round(len(lead_times) / (WINDOW_DAYS / 7), 1), "per week"),
        Metric("change_failure_rate", round(failure_rate, 1), "%"),
    ]
    if lead_times:
        metrics.append(Metric("lead_time_for_changes", round(median(lead_times), 2), "h"))
    if recoveries:
        metrics.append(Metric("time_to_restore", round(median(recoveries), 2), "h"))
    return metrics


def fetch_runs(env: Mapping[str, str] = os.environ) -> list[dict[str, Any]]:
    """The 100 most recent runs of the current workflow. Raises `ValueError` outside Actions."""
    repository, token = env.get("GITHUB_REPOSITORY"), env.get("GITHUB_TOKEN")
    # "owner/repo/.github/workflows/ci.yml@refs/heads/main" -> "ci.yml"
    workflow = env.get("GITHUB_WORKFLOW_REF", "").split("@")[0].rsplit("/", 1)[-1]
    if not (repository and token and workflow):
        raise ValueError("GITHUB_REPOSITORY, GITHUB_TOKEN and GITHUB_WORKFLOW_REF are required")
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repository}/actions/workflows/{workflow}/runs"
        f"?branch={env.get('DORA_BRANCH', 'master')}&event=push&per_page=100",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        runs: list[dict[str, Any]] = json.load(response)["workflow_runs"]
    return runs


def add_dora(metrics: list[Metric], notes: list[str]) -> None:
    """Fill `metrics`; problems become notes, so the analysis itself never fails."""
    try:
        metrics.extend(delivery_metrics(fetch_runs(), datetime.now(UTC)))
    except (OSError, ValueError) as exc:  # URLError is an OSError
        notes.append(f"DORA metrics unavailable: {exc}")
        return
    if not metrics:
        notes.append(f"DORA metrics: no finished runs in the last {WINDOW_DAYS} days")

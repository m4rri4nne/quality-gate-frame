"""Colored console reporter."""

from __future__ import annotations

from itertools import groupby

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from tqf.core.models import Report

_STYLE = {"error": "bold red", "warn": "yellow", "info": "cyan"}


def render(report: Report, console: Console | None = None) -> None:
    console = console or Console()

    for err in report.errors:
        console.print(f"[red]could not parse[/red] {err}", markup=True, highlight=False)

    for file, group in groupby(report.findings, key=lambda f: f.file):
        console.print(f"\n[bold]{file}[/bold]", highlight=False)
        for f in group:
            style = _STYLE[f.severity]
            console.print(
                f"  {f.line:>4}  [{style}]{f.severity:<5}[/{style}]  {f.rule_id}  "
                f"[dim]{f.test}[/dim]  {f.message}",
                highlight=False,
            )

    for note in report.notes:
        console.print(f"[dim]{note}[/dim]", highlight=False)

    if report.failures:
        console.print(f"\n[bold red]Failed tests ({len(report.failures)})[/bold red]")
        for failure in report.failures:
            where = f"  [dim]{failure.file}:{failure.line}[/dim]" if failure.file else ""
            console.print(
                f"  [red]{failure.outcome:<6}[/red] {escape(failure.test)}{where}",
                highlight=False,
            )
            for text in failure.message.strip().splitlines()[:3]:
                console.print(f"           {escape(text)}", highlight=False)

    if report.metrics:
        metrics = Table(title="Metrics", show_header=False, box=None, title_justify="left")
        for m in report.metrics:
            bound = "limit" if m.direction == "max" else "min"
            limit = f" ({bound} {m.threshold:g})" if m.threshold is not None else ""
            style = {True: "green", False: "bold red", None: "white"}[m.ok]
            metrics.add_row(m.name, f"[{style}]{m.value:g} {m.unit}[/{style}]{limit}")
        console.print()
        console.print(metrics)

    summary = Table(title="Summary", show_header=False, box=None, title_justify="left")
    summary.add_row("Files", str(len(report.files)))
    summary.add_row("Tests", str(len(report.tests)))
    if report.metrics:  # only with test results
        summary.add_row("Failed tests", str(len(report.failures)))
    for sev in ("error", "warn", "info"):
        summary.add_row(sev, f"[{_STYLE[sev]}]{report.count(sev)}[/{_STYLE[sev]}]")
    console.print()
    console.print(summary)

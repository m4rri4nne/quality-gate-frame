"""Command line interface: `tqf analyze <paths>`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from tqf import __version__
from tqf.analyzers.agent import DEFAULT_MODEL, review_findings, strands_ask
from tqf.analyzers.delivery import add_dora
from tqf.analyzers.dynamic.data_constraint import DataConstraintAnalyzer, DataConstraintConfig
from tqf.analyzers.dynamic.duration import DurationAnalyzer, DurationConfig
from tqf.core.engine import Engine, load_rules
from tqf.core.models import Report
from tqf.reporters import console as console_reporter

app = typer.Typer(help="TQF - Test Quality Framework", no_args_is_help=True, add_completion=False)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"tqf {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show version.")
    ] = False,
) -> None:
    pass


@app.command()
def analyze(
    paths: Annotated[
        list[Path] | None, typer.Argument(help="Files or directories to analyze.")
    ] = None,
    junit: Annotated[
        list[str] | None,
        typer.Option(
            "--junit",
            help="Result glob: JUnit, NUnit 3 or xUnit v2 XML (repeatable); older runs = history.",
        ),
    ] = None,
    slow_test: Annotated[
        float, typer.Option(help="Seconds above which a test is reported as slow (TQ101).")
    ] = 1.0,
    max_slow_tests: Annotated[
        int | None,
        typer.Option(min=0, help="Maximum number of slow tests (default: no limit)."),
    ] = None,
    suite_budget: Annotated[
        float, typer.Option(help="Suite time budget in seconds (DORA: under 10 minutes).")
    ] = 600.0,
    min_self_sufficient: Annotated[
        float, typer.Option(help="Minimum % of tests that run without missing test data.")
    ] = 90.0,
    dora: Annotated[
        bool,
        typer.Option("--dora", help="Add DORA delivery metrics (needs the GitHub Actions env)."),
    ] = False,
    agent: Annotated[
        bool,
        typer.Option("--agent", help="AI review of the findings (sends source code to the model)."),
    ] = False,
    agent_model: Annotated[
        str | None, typer.Option(help=f"Gemini model ID for --agent (default: {DEFAULT_MODEL}).")
    ] = None,
) -> None:
    """Analyze the quality of the tests under PATHS (default: current directory)."""
    cfg = DurationConfig(
        slow_test_seconds=slow_test,
        suite_budget_seconds=suite_budget,
        max_slow_tests=max_slow_tests,
    )
    data_cfg = DataConstraintConfig(min_self_sufficient_pct=min_self_sufficient)
    engine = Engine(analyzers=[DurationAnalyzer(cfg), DataConstraintAnalyzer(data_cfg)])
    report = engine.analyze(paths or [Path(".")], junit=junit or [])
    if dora:
        add_dora(report.dora, report.notes)
    console_reporter.render(report)
    if agent:
        shown = len(report.notes)
        _add_agent_review(report, agent_model)
        console_reporter.render_reviews(report, report.notes[shown:])


def _add_agent_review(report: Report, model: str | None) -> None:
    try:
        ask = strands_ask(model, Path.cwd())
    except ImportError:
        report.notes.append("--agent needs the extra: uv sync --extra agent")
        return
    except ValueError as exc:
        report.notes.append(str(exc))
        return
    review_findings(report, ask, progress=lambda text: typer.echo(text, err=True))


@app.command()
def rules() -> None:
    """List the available static rules."""
    table = Table("ID", "Severity", "Description")
    for rule in load_rules():
        table.add_row(rule.id, rule.default_severity, rule.title)
    Console().print(table)


def run() -> None:
    """Console-script entry point.

    click expands wildcards in argv on Windows, which would split `--junit "reports/*.xml"`
    into several arguments; TQF expands its own globs, so that is turned off.
    """
    app(windows_expand_args=False)


if __name__ == "__main__":  # pragma: no cover
    run()

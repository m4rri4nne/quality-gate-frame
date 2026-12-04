"""Command line interface: `tqf analyze <paths>`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from tqf import __version__
from tqf.core.engine import Engine, load_rules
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
) -> None:
    """Analyze the quality of the tests under PATHS (default: current directory)."""
    report = Engine().analyze(paths or [Path(".")])
    console_reporter.render(report)


@app.command()
def rules() -> None:
    """List the available static rules."""
    table = Table("ID", "Severity", "Description")
    for rule in load_rules():
        table.add_row(rule.id, rule.default_severity, rule.title)
    Console().print(table)


if __name__ == "__main__":  # pragma: no cover
    app()

"""File-system helpers shared by the discovery adapters."""

from __future__ import annotations

from pathlib import Path

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".tox",
    ".mypy_cache",
    "build",
    "dist",
    "bin",
    "obj",
    "packages",
    "coverage",
    "playwright-report",
    "test-results",
}


def display_path(path: Path) -> str:
    """Path relative to the working directory (posix style) when possible."""
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()

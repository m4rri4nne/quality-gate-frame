"""The contract every language discovery adapter implements."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from tqf.core.models import TestCase


class Adapter(Protocol):
    name: str

    def find_files(self, paths: Iterable[Path]) -> list[Path]:
        """Source files (under files/directories in `paths`) that this adapter understands."""
        ...

    def parse_file(self, path: Path) -> list[TestCase]:
        """Discover tests in one file. Raises SyntaxError/UnicodeDecodeError if unreadable."""
        ...

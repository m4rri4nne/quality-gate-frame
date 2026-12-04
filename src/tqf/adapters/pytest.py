"""Discovers pytest/unittest style tests statically, via `ast` (no imports, no execution)."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator
from pathlib import Path

from tqf.core.models import TestCase

_IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".tox",
    ".mypy_cache",
    "build",
    "dist",
}
_FuncDef = ast.FunctionDef | ast.AsyncFunctionDef


# Pattern of the file, it will applies only to Python projects - Need to change in the future for
# other languages.
def _is_test_file(path: Path) -> bool:
    return path.suffix == ".py" and (path.name.startswith("test_") or path.stem.endswith("_test"))


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# Check if the class in the file is a test class, can applies to Python projects only.
def _is_test_class(node: ast.ClassDef) -> bool:
    if node.name.startswith("Test"):
        return True
    return any(
        (isinstance(b, ast.Name) and b.id.endswith("TestCase"))
        or (isinstance(b, ast.Attribute) and b.attr.endswith("TestCase"))
        for b in node.bases
    )


class PytestAdapter:
    name = "pytest"

    def find_files(self, paths: Iterable[Path]) -> list[Path]:
        files: set[Path] = set()
        for p in paths:
            if p.is_file():
                if p.suffix == ".py":
                    files.add(p)
            elif p.is_dir():
                files.update(
                    f
                    for f in p.rglob("*.py")
                    if _is_test_file(f) and not _IGNORED_DIRS.intersection(f.relative_to(p).parts)
                )
        return sorted(files)

    def parse_source(self, source: str, filename: str = "<memory>") -> list[TestCase]:
        """Raises SyntaxError if `source` is not valid Python."""
        tree = ast.parse(source, filename=filename)
        return list(self._collect(tree.body, filename, None))

    def parse_file(self, path: Path) -> list[TestCase]:
        return self.parse_source(path.read_text(encoding="utf-8-sig"), _display_path(path))

    def _collect(
        self, body: list[ast.stmt], filename: str, cls: ast.ClassDef | None
    ) -> Iterator[TestCase]:
        for node in body:
            if isinstance(node, _FuncDef) and node.name.startswith("test"):
                yield TestCase(
                    name=node.name,
                    file=filename,
                    line=node.lineno,
                    end_line=node.end_lineno or node.lineno,
                    node=node,
                    class_node=cls,
                )
            elif isinstance(node, ast.ClassDef) and cls is None and _is_test_class(node):
                yield from self._collect(node.body, filename, node)

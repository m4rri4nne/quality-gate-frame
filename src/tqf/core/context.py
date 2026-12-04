"""RunContext: everything a dynamic analyzer may look at, and the JUnit <-> AST ID mapper."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from tqf.core.models import Run, TestCase


def strip_params(name: str) -> str:
    """`test_ok[chrome-1]` -> `test_ok`; `Add(1,2)` -> `Add` (pytest and NUnit/xUnit arguments)."""
    return name.split("[", 1)[0].split("(", 1)[0]


def _module_suffixes(file: str) -> list[str]:
    """`tests/test_login.py` -> [`tests.test_login`, `test_login`].

    JUnit classnames are relative to pytest's rootdir, which may differ from where tqf runs,
    so every dotted suffix of the module path is indexed.
    """
    parts = PurePosixPath(file).with_suffix("").parts
    return [".".join(parts[i:]) for i in range(len(parts))]


def _join_dots(*parts: str | None) -> str:
    return ".".join(p for p in parts if p)


@dataclass
class RunContext:
    tests: list[TestCase]
    runs: list[Run] = field(default_factory=list)  # oldest first; the last one is "latest"
    _index: dict[str, list[TestCase]] = field(init=False, repr=False, default_factory=dict)

    def __post_init__(self) -> None:
        index: dict[str, list[TestCase]] = defaultdict(list)
        for t in self.tests:
            if t.language == "csharp":
                # results report "Namespace.Class" (nested: "Outer+Inner"); index every suffix
                full = _join_dots(t.namespace, t.class_name).split(".")
                for i in range(len(full)):
                    index[f"{'.'.join(full[i:])}::{t.name}"].append(t)
                continue
            for module in _module_suffixes(t.file):
                index[f"{module}::{t.qualified_name}"].append(t)
        self._index = dict(index)

    def lookup(self, classname: str, name: str) -> TestCase | None:
        """Map a JUnit (classname, name) to the discovered TestCase.

        ("tests.test_login.TestLogin", "test_ok[chrome]") -> TestLogin::test_ok
        Returns None for tests that no longer exist or whose mapping is ambiguous.
        """
        parts = classname.split(".") if classname else []
        base = strip_params(name)
        found: dict[tuple[str, str], TestCase] = {}
        # C#/.NET: the whole classname is "Namespace.Class" (nested classes use "+")
        for t in self._index.get(f"{classname.replace('+', '.')}::{base}", []):
            if t.language == "csharp":
                found[(t.file, t.qualified_name)] = t
        # the boundary between module and class names is unknown: try every split
        for i in range(len(parts), 0, -1):
            module, classes = ".".join(parts[:i]), parts[i:]
            key = f"{module}::{'::'.join([*classes, base])}"
            for t in self._index.get(key, []):
                found[(t.file, t.qualified_name)] = t
        return next(iter(found.values())) if len(found) == 1 else None

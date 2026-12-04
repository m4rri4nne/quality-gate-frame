"""RunContext: everything a dynamic analyzer may look at, and the JUnit <-> AST ID mapper."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from tqf.core.models import Run, TestCase


def strip_params(name: str) -> str:
    """`test_ok[chrome-1]` -> `test_ok`; `Add(1,2)` -> `Add` (pytest and NUnit/xUnit arguments)."""
    return name.split("[", 1)[0].split("(", 1)[0]


def _file_suffixes(file: str) -> list[str]:
    """`e2e/login.spec.ts` -> [`e2e/login.spec.ts`, `login.spec.ts`]."""
    parts = PurePosixPath(file).parts
    return ["/".join(parts[i:]) for i in range(len(parts))]


def _module_suffixes(file: str) -> list[str]:
    """`tests/test_login.py` -> [`tests.test_login`, `test_login`].

    JUnit classnames are relative to pytest's rootdir, which may differ from where tqf runs,
    so every dotted suffix of the module path is indexed.
    """
    parts = PurePosixPath(file).with_suffix("").parts
    return [".".join(parts[i:]) for i in range(len(parts))]


_TS_FILE = re.compile(r"^(.*\.[cm]?tsx?)(?::\d+)*$")
_PROJECT_PREFIX = re.compile(r"^\[[^\]]*\]\s*›\s*")


def _norm_title(title: str) -> str:
    """`Suite › test`, `Suite > test` and `Suite test` (jest-junit) all become `Suite test`."""
    return " ".join(title.replace("›", " ").replace(" > ", " ").split())


def _ts_file_of(classname: str) -> str | None:
    """Playwright: `[chromium] › a/b.spec.ts:3:1`; Vitest: `a/b.spec.ts`. None: no file in it."""
    for part in reversed(_PROJECT_PREFIX.sub("", classname).split("›")):
        if m := _TS_FILE.match(part.strip()):
            return m.group(1)
    return None


def _join_dots(*parts: str | None) -> str:
    return ".".join(p for p in parts if p)


@dataclass
class RunContext:
    tests: list[TestCase]
    runs: list[Run] = field(default_factory=list)  # oldest first; the last one is "latest"
    _index: dict[str, list[TestCase]] = field(init=False, repr=False, default_factory=dict)
    _ts_index: dict[str, list[TestCase]] = field(init=False, repr=False, default_factory=dict)

    def __post_init__(self) -> None:
        index: dict[str, list[TestCase]] = defaultdict(list)
        ts_index: dict[str, list[TestCase]] = defaultdict(list)
        for t in self.tests:
            if t.language == "typescript":
                # results carry the file and/or the title path; index both ways
                title = _norm_title(" ".join(p for p in (t.class_name, t.name) if p))
                ts_index[f"::{title}"].append(t)
                for module in _file_suffixes(t.file):
                    ts_index[f"{module}::{title}"].append(t)
                continue
            if t.language == "csharp":
                # results report "Namespace.Class" (nested: "Outer+Inner"); index every suffix
                full = _join_dots(t.namespace, t.class_name).split(".")
                for i in range(len(full)):
                    index[f"{'.'.join(full[i:])}::{t.name}"].append(t)
                continue
            for module in _module_suffixes(t.file):
                index[f"{module}::{t.qualified_name}"].append(t)
        self._index = dict(index)
        self._ts_index = dict(ts_index)

    def lookup(self, classname: str, name: str) -> TestCase | None:
        """Map a JUnit (classname, name) to the discovered TestCase.

        ("tests.test_login.TestLogin", "test_ok[chrome]") -> TestLogin::test_ok
        Returns None for tests that no longer exist or whose mapping is ambiguous.
        """
        if self._ts_index and (hit := self._lookup_typescript(classname, name)) is not None:
            return hit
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

    def _lookup_typescript(self, classname: str, name: str) -> TestCase | None:
        """Playwright/Vitest give file + title path; jest-junit gives only the title path."""
        title = _norm_title(name)
        file = _ts_file_of(classname)
        # the result's path may be longer than ours (different rootdir): try its suffixes too
        keys = (
            [f"{suffix}::{title}" for suffix in _file_suffixes(file)]
            if file
            else [f"::{title}", f"::{_norm_title(classname)}"]
        )
        for key in keys:
            candidates = self._ts_index.get(key, [])
            if len(candidates) == 1:
                return candidates[0]
        return None

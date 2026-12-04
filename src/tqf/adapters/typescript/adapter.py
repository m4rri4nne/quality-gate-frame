"""Discovers TypeScript tests statically with tree-sitter - no build, no execution.

Understands the `describe` / `test` / `it` family shared by Playwright Test, Jest, Vitest and
Mocha: `test.describe(...)`, `test.describe.serial/parallel(...)`, `test.skip/fixme/fail/only`,
`it.each(table)(...)`, `xit` / `xtest` / `xdescribe`, and tests declared inside loops or helpers.
Hooks (`beforeEach`, ...), `test.use`, `test.extend` and `test.step` are not tests.

A test is identified by its file plus its title path (`describe` titles, then the test title),
which is what Playwright, Vitest and jest-junit write into their result files.

Known limits: parametrized tests whose title is built at runtime (`${name}`, `%s`) cannot be
matched to results; assertions inside helper functions are not seen (see `facts.py`); only
TypeScript files are discovered (`.ts`, `.tsx`, `.mts`, `.cts`).
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from tqf.adapters.paths import IGNORED_DIRS, display_path
from tqf.adapters.typescript.facts import (
    SKIP_METHODS,
    call_args,
    documented,
    extract_facts,
    is_function,
    skip_call,
    text,
)
from tqf.core.models import SkipInfo, TestCase

TS_SUFFIXES = (".ts", ".tsx", ".mts", ".cts")
TITLE_SEPARATOR = " › "  # what Playwright prints between describe and test titles

_TEST_BASES = frozenset({"test", "it", "xtest", "xit", "fit"})
_GROUP_BASES = frozenset({"describe", "xdescribe", "fdescribe"})
_TEST_MODIFIERS = frozenset(
    {"only", "skip", "fixme", "fail", "failing", "slow", "each", "concurrent", "sequential"}
)
_GROUP_MODIFIERS = frozenset(
    {"only", "skip", "fixme", "serial", "parallel", "each", "concurrent", "sequential"}
)
_NON_TEST_MODIFIERS = frozenset(
    {"beforeEach", "afterEach", "beforeAll", "afterAll", "use", "extend", "step", "configure"}
)
_SKIPPING = frozenset({"skip", "fixme", "fail", "failing"})

_TS = Parser(Language(tree_sitter_typescript.language_typescript()))
_TSX = Parser(Language(tree_sitter_typescript.language_tsx()))


def _is_test_file(path: Path) -> bool:
    name = path.name
    if name.endswith(".d.ts") or not name.endswith(TS_SUFFIXES):
        return False
    stem = name.rsplit(".", 1)[0]
    return stem.endswith((".spec", ".test")) or "__tests__" in path.parts


def _string_value(node: Node) -> str:
    """`'a'`, `"a"`, `` `a ${b}` `` -> the text between the quotes; anything else as written."""
    if node.type in ("string", "template_string"):
        return text(node)[1:-1]
    return text(node)


@dataclass
class _Group:
    title: str | None = None
    parent: _Group | None = None
    skips: list[SkipInfo] = field(default_factory=list)  # filled while the group is walked

    def titles(self) -> list[str]:
        above = self.parent.titles() if self.parent else []
        return [*above, self.title] if self.title else above

    def inherited_skips(self) -> list[SkipInfo]:
        above = self.parent.inherited_skips() if self.parent else []
        return [*above, *self.skips]


@dataclass
class _Pending:
    test: TestCase
    group: _Group
    own_skips: list[SkipInfo]
    callback: Node


def _callee(call: Node) -> tuple[str, list[str]] | None:
    """`test.describe.serial(..)` -> ("test", ["describe", "serial"]); `it.each(t)(..)` likewise."""
    fn = call.child_by_field_name("function")
    while fn is not None and fn.type == "call_expression":  # it.each(table)('title', fn)
        fn = fn.child_by_field_name("function")
    names: list[str] = []
    while fn is not None and fn.type == "member_expression":
        names.append(text(fn.child_by_field_name("property")))
        fn = fn.child_by_field_name("object")
    if fn is None or fn.type != "identifier":
        return None
    return text(fn), names[::-1]


def _marker(base: str, mods: list[str]) -> str:
    return ".".join([base, *(m for m in mods if m != "each")])


class TypeScriptAdapter:
    name = "typescript"

    def find_files(self, paths: Iterable[Path]) -> list[Path]:
        files: set[Path] = set()
        for p in paths:
            if p.is_file():
                if p.name.endswith(TS_SUFFIXES) and not p.name.endswith(".d.ts"):
                    files.add(p)
            elif p.is_dir():
                for root, dirs, names in os.walk(p):
                    dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]  # never enter these
                    files.update(f for n in names if _is_test_file(f := Path(root, n)))
        return sorted(files)

    def parse_file(self, path: Path) -> list[TestCase]:
        return self.parse_source(path.read_text(encoding="utf-8-sig"), display_path(path))

    def parse_source(self, source: str, filename: str = "<memory>") -> list[TestCase]:
        parser = _TSX if filename.endswith(".tsx") else _TS
        root = parser.parse(source.encode("utf-8")).root_node
        pending: list[_Pending] = []
        self._visit(root, _Group(), filename, pending)
        tests: list[TestCase] = []
        for item in pending:  # group-level skips are known only once the group was fully walked
            facts = extract_facts(item.callback)
            facts.skips = [*item.own_skips, *facts.skips, *item.group.inherited_skips()]
            item.test.facts = facts
            tests.append(item.test)
        return tests

    def _visit(self, node: Node, group: _Group, file: str, out: list[_Pending]) -> None:
        for child in node.children:
            if child.type == "call_expression" and self._declaration(child, group, file, out):
                continue
            self._visit(child, group, file, out)

    def _declaration(self, call: Node, group: _Group, file: str, out: list[_Pending]) -> bool:
        """Handle a `describe` / `test` call. False: not one, so keep looking inside it."""
        callee = _callee(call)
        if callee is None:
            return False
        base, mods = callee
        args = call_args(call)
        line = call.start_point[0] + 1
        is_group = base in _GROUP_BASES or (base in _TEST_BASES and "describe" in mods)
        if is_group:
            marker = _marker(base, mods)
            mods = [m for m in mods if m != "describe"]
            if not args or not is_function(args[-1]) or not set(mods) <= _GROUP_MODIFIERS:
                return False  # e.g. test.describe.configure({ mode: "serial" })
            title = _string_value(args[0]) if len(args) > 1 and not is_function(args[0]) else None
            inner = _Group(title, group)
            if base == "xdescribe" or _SKIPPING & set(mods):
                inner.skips.append(SkipInfo(line, marker, False, False))
            self._visit(args[-1], inner, file, out)
            return True
        if base not in _TEST_BASES:
            return False
        if _NON_TEST_MODIFIERS & set(mods):
            return True  # hooks, test.use, test.extend, test.step: nothing to discover inside
        if not set(mods) <= _TEST_MODIFIERS:
            return False
        if len(args) >= 2 and is_function(args[-1]) and not is_function(args[0]):
            skips: list[SkipInfo] = []
            if base in ("xtest", "xit") or _SKIPPING & set(mods):
                skips.append(SkipInfo(line, _marker(base, mods), False, False))
            name_node = args[0]
            test = TestCase(
                name=_string_value(name_node),
                file=file,
                line=line,
                end_line=call.end_point[0] + 1,
                node=call,
                class_name=TITLE_SEPARATOR.join(group.titles()) or None,
                language="typescript",
            )
            out.append(_Pending(test, group, skips, args[-1]))
            return True
        # `test.skip(browserName === "firefox", "reason")` directly in a describe: skips the group
        if (skip := skip_call(call)) is not None:
            method, skip_args = skip
            reason = skip_args[1] if len(skip_args) > 1 else None
            if method in SKIP_METHODS:
                group.skips.append(SkipInfo(line, f"{base}.{method}()", documented(reason)))
            return True
        return False

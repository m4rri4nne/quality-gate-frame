"""Discovers C# tests (NUnit, xUnit, MSTest) statically with tree-sitter - no build, no execution.

A method is a test when it carries one of the framework attributes in `TEST_ATTRIBUTES`
(`[Test]`, `[TestCase]`, `[Fact]`, `[Theory]`, `[TestMethod]`, ...). Namespaces (block-scoped and
file-scoped) and nested classes are tracked, so a test is identified the way the result files
report it: `Namespace.Class` + method name.

Known limits: tests inherited from a base class are reported by the test runners under the derived
class and are not mapped; partial classes are treated per declaration.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import tree_sitter_c_sharp
from tree_sitter import Language, Node, Parser

from tqf.adapters.csharp_facts import extract_facts
from tqf.adapters.paths import IGNORED_DIRS, display_path
from tqf.core.models import TestCase

TEST_ATTRIBUTES = frozenset(
    {
        "Test",
        "TestCase",
        "TestCaseSource",  # NUnit
        "Fact",
        "Theory",  # xUnit
        "TestMethod",
        "DataTestMethod",  # MSTest
    }
)
_TYPE_DECLARATIONS = {
    "class_declaration",
    "struct_declaration",
    "record_declaration",
    "record_struct_declaration",
}

_PARSER = Parser(Language(tree_sitter_c_sharp.language()))


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8") if node is not None and node.text is not None else ""


def _attribute_names(method: Node) -> set[str]:
    """`[Test]`, `[NUnit.Framework.Test]`, `[TestAttribute]` -> {"Test"}."""
    names: set[str] = set()
    for lst in method.children:
        if lst.type != "attribute_list":
            continue
        for attr in lst.children:
            if attr.type == "attribute":
                last = _text(attr.child_by_field_name("name")).rsplit(".", 1)[-1]
                names.add(last.removesuffix("Attribute"))
    return names


def _body(node: Node) -> Node | None:
    return node.child_by_field_name("body") or next(
        (c for c in node.children if c.type == "declaration_list"), None
    )


def _join(*parts: str | None) -> str:
    return ".".join(p for p in parts if p)


class CSharpAdapter:
    name = "csharp"

    def find_files(self, paths: Iterable[Path]) -> list[Path]:
        files: set[Path] = set()
        for p in paths:
            if p.is_file():
                if p.suffix == ".cs":
                    files.add(p)
            elif p.is_dir():
                files.update(
                    f
                    for f in p.rglob("*.cs")
                    if not IGNORED_DIRS.intersection(f.relative_to(p).parts)
                )
        return sorted(files)

    def parse_file(self, path: Path) -> list[TestCase]:
        return self.parse_source(path.read_text(encoding="utf-8-sig"), display_path(path))

    def parse_source(self, source: str, filename: str = "<memory>") -> list[TestCase]:
        root = _PARSER.parse(source.encode("utf-8")).root_node
        found: list[TestCase] = []
        self._scan(root, filename, namespace="", classes=[], class_attrs=[], out=found)
        return found

    def _scan(
        self,
        container: Node,
        file: str,
        namespace: str,
        classes: list[str],
        class_attrs: list[Node],
        out: list[TestCase],
    ) -> None:
        for child in container.children:
            kind = child.type
            if kind == "file_scoped_namespace_declaration":
                # applies to every following sibling declaration in the file
                namespace = _text(child.child_by_field_name("name"))
            elif kind == "namespace_declaration":
                body = _body(child)
                if body is not None:
                    inner = _join(namespace, _text(child.child_by_field_name("name")))
                    self._scan(body, file, inner, classes, class_attrs, out)
            elif kind in _TYPE_DECLARATIONS:
                body = _body(child)
                if body is not None:
                    name = _text(child.child_by_field_name("name"))
                    attrs = [c for c in child.children if c.type == "attribute_list"]
                    self._scan(body, file, namespace, [*classes, name], [*class_attrs, *attrs], out)
            elif kind == "method_declaration" and classes:
                if _attribute_names(child) & TEST_ATTRIBUTES:
                    name_node = child.child_by_field_name("name")
                    out.append(
                        TestCase(
                            name=_text(name_node),
                            file=file,
                            line=(name_node or child).start_point[0] + 1,
                            end_line=child.end_point[0] + 1,
                            node=child,
                            class_node=None,
                            class_name=".".join(classes),
                            namespace=namespace or None,
                            language="csharp",
                            facts=extract_facts(child, class_attrs),
                        )
                    )

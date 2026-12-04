"""Extracts language-neutral `TestFacts` from a C# test method (tree-sitter).

Recognized assertion styles: NUnit / xUnit / MSTest `Assert.*` (+ `CollectionAssert`,
`StringAssert`, ...), FluentAssertions `.Should()`, Shouldly `.Should*()`, and mock verification
(`Verify*` for Moq, `Received` / `DidNotReceive` for NSubstitute). Anything else is not counted,
so a test that only uses an unlisted assertion library looks assertion-free: extend the sets below.

Recognized skips: `[Ignore]`, `[Explicit]` (NUnit/MSTest), `[Fact(Skip = ...)]` / `[Theory(Skip =
...)]` (xUnit), `[TestCase(..., Ignore = ...)]`, and `Assert.Ignore/Inconclusive/Skip()` calls.
"""

from __future__ import annotations

from collections.abc import Iterator

from tree_sitter import Node

from tqf.core.models import AssertionInfo, AssertionKind, SkipInfo, TestFacts

ASSERT_RECEIVERS = frozenset(
    {"Assert", "CollectionAssert", "StringAssert", "FileAssert", "DirectoryAssert"}
)
MOCK_VERIFY = frozenset(
    {
        "Verify",
        "VerifyAll",
        "VerifyNoOtherCalls",
        "Received",
        "DidNotReceive",
        "ReceivedWithAnyArgs",
    }
)
_SKIP_CALLS = frozenset({"Ignore", "Inconclusive", "Skip"})
_NOT_NULL = frozenset({"NotNull", "IsNotNull"})
_EQUALITY = frozenset({"Equal", "AreEqual", "Same", "AreSame"})
_STRING_NODES = {
    "string_literal",
    "verbatim_string_literal",
    "raw_string_literal",
    "interpolated_string_expression",
}


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8") if node is not None and node.text is not None else ""


def _descendants(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def _base_name(node: Node | None) -> str:
    """`Throws<T>` (generic_name) -> "Throws"; identifiers as is."""
    if node is None:
        return ""
    if node.type == "generic_name":
        return _text(next((c for c in node.children if c.type == "identifier"), None))
    return _text(node)


def _call_parts(call: Node) -> tuple[str, str]:
    """`NUnit.Assert.That(..)` -> ("Assert", "That"); `Foo()` -> ("", "Foo")."""
    fn = call.child_by_field_name("function")
    if fn is None:
        return "", ""
    if fn.type == "member_access_expression":
        receiver = _text(fn.child_by_field_name("expression")).rsplit(".", 1)[-1]
        return receiver, _base_name(fn.child_by_field_name("name"))
    return "", _base_name(fn)


def _args(call: Node) -> list[Node]:
    arg_list = call.child_by_field_name("arguments")
    if arg_list is None:
        return []
    return [a.children[-1] for a in arg_list.children if a.type == "argument" and a.children]


def _is_bool(node: Node, value: str) -> bool:
    return node.type == "boolean_literal" and _text(node) == value


def _fluent_kind(should_call: Node) -> AssertionKind:
    """Kind of the assertion in `x.Should().<Method>(...)`, looking at the chained call."""
    member = should_call.parent
    outer = member.parent if member is not None else None
    if outer is not None and outer.type == "invocation_expression":
        _, method = _call_parts(outer)
        if method == "NotBeNull":
            return "not_none"
    return "other"


def _classify_assert_call(method: str, args: list[Node]) -> AssertionKind:
    if method == "Pass":
        return "constant"
    if method in ("True", "IsTrue") and args and _is_bool(args[0], "true"):
        return "constant"
    if method in ("False", "IsFalse") and args and _is_bool(args[0], "false"):
        return "constant"
    if method in _NOT_NULL:
        return "not_none"
    if method in _EQUALITY and len(args) >= 2 and _text(args[0]) == _text(args[1]):
        return "self_compare"
    if method == "That" and args:
        if _is_bool(args[0], "true") and (len(args) == 1 or _text(args[1]) == "Is.True"):
            return "constant"
        if len(args) >= 2:
            constraint = args[1]
            if _text(constraint) == "Is.Not.Null":
                return "not_none"
            if constraint.type == "invocation_expression":
                fn = _text(constraint.child_by_field_name("function"))
                inner = _args(constraint)
                if (
                    fn in ("Is.EqualTo", "Is.SameAs")
                    and inner
                    and _text(inner[0]) == _text(args[0])
                ):
                    return "self_compare"
    return "other"


def _classify_call(call: Node) -> AssertionKind | None:
    receiver, method = _call_parts(call)
    if receiver in ASSERT_RECEIVERS:
        if method in _SKIP_CALLS or method == "Multiple":  # skips / wrapper: not assertions
            return None
        return _classify_assert_call(method, _args(call))
    if method == "Should" and receiver:  # FluentAssertions
        return _fluent_kind(call)
    if method.startswith("Should") and receiver:  # Shouldly
        return "not_none" if method == "ShouldNotBeNull" else "other"
    if method in MOCK_VERIFY:
        return "other"
    return None


def _documented(value: Node | None) -> bool:
    """A reason counts when it is non-blank text, or an expression we cannot judge (a constant)."""
    if value is None or value.type == "null_literal":
        return False
    if value.type in _STRING_NODES:
        return bool(_text(value).lstrip("@$").strip('"').strip())
    return True


def _attribute_name(attr: Node) -> str:
    return _text(attr.child_by_field_name("name")).rsplit(".", 1)[-1].removesuffix("Attribute")


def _attribute_args(attr: Node) -> list[tuple[str | None, Node]]:
    arg_list = next((c for c in attr.children if c.type == "attribute_argument_list"), None)
    out: list[tuple[str | None, Node]] = []
    for arg in arg_list.children if arg_list is not None else []:
        if arg.type == "attribute_argument" and arg.children:
            name = arg.child_by_field_name("name")
            out.append((_text(name) if name is not None else None, arg.children[-1]))
    return out


def _attribute_skips(attr_lists: list[Node], class_level: bool) -> list[SkipInfo]:
    skips: list[SkipInfo] = []
    for lst in attr_lists:
        for attr in (c for c in lst.children if c.type == "attribute"):
            name, args = _attribute_name(attr), _attribute_args(attr)
            line = attr.start_point[0] + 1
            named = {n: v for n, v in args if n is not None}
            positional = [v for n, v in args if n is None]
            if name in ("Ignore", "Explicit"):
                reason = (
                    positional[0]
                    if positional
                    else named.get("Reason") or named.get("IgnoreMessage")
                )
                skips.append(SkipInfo(line, f"[{name}]", _documented(reason)))
            elif class_level:
                continue
            elif name in ("Fact", "Theory") and "Skip" in named:
                skips.append(SkipInfo(line, f"[{name}(Skip)]", _documented(named["Skip"])))
            elif name == "TestCase" and "Ignore" in named:
                skips.append(SkipInfo(line, "[TestCase(Ignore)]", _documented(named["Ignore"])))
    return skips


def extract_facts(method: Node, class_attribute_lists: list[Node] | None = None) -> TestFacts:
    """`class_attribute_lists`: attribute lists of enclosing classes (class-level `[Ignore]`)."""
    assertions: list[AssertionInfo] = []
    skips = _attribute_skips(class_attribute_lists or [], class_level=True)
    skips += _attribute_skips([c for c in method.children if c.type == "attribute_list"], False)

    body = method.child_by_field_name("body")  # block or `=> expression`
    for node in _descendants(body) if body is not None else ():
        if node.type != "invocation_expression":
            continue
        line = node.start_point[0] + 1
        receiver, name = _call_parts(node)
        if receiver in ASSERT_RECEIVERS and name in _SKIP_CALLS:
            args = _args(node)
            skips.append(
                SkipInfo(line, f"{receiver}.{name}()", _documented(args[0] if args else None))
            )
            continue
        kind = _classify_call(node)
        if kind is not None:
            assertions.append(AssertionInfo(line, kind))
    assertions.sort(key=lambda a: a.line)
    return TestFacts(assertions=assertions, skips=skips)

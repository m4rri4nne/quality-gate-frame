"""Extracts language-neutral `TestFacts` from a TypeScript test body (tree-sitter).

Recognized assertion styles: `expect(...)` chains (Jest, Vitest, Playwright incl. `expect.soft` /
`expect.poll`, chai `expect`) and `assert` / `assert.*` (node:assert, chai, sinon). A bare
`expect(x)` with no matcher is not an assertion. `expect.assertions(n)` is not one either.
Assertions made inside helper functions or page objects are invisible to a static pass: a test
that only delegates to a helper looks assertion-free.

Recognized in-body skips: Playwright `test.skip(...)`, `test.fixme(...)`, `test.fail(...)` and
`testInfo.skip(...)`; the second argument is the reason. Skips declared on the test or on its
`describe` (`it.skip`, `test.fixme('title', fn)`, `describe.skip`, ...) are added by the adapter.
"""

from __future__ import annotations

from collections.abc import Iterator

from tree_sitter import Node

from tqf.core.models import AssertionInfo, AssertionKind, SkipInfo, TestFacts

FUNCTION_NODES = frozenset(
    {
        "arrow_function",
        "function_expression",
        "function",  # older grammar versions
        "function_declaration",
        "generator_function",
    }
)
_LITERALS = frozenset({"number", "string", "true", "false", "null"})
_EQUALITY = frozenset(
    {"toBe", "toEqual", "toStrictEqual", "toMatchObject", "equal", "eql", "equals"}
)
_ASSERT_EQUALITY = frozenset({"equal", "strictEqual", "deepEqual", "deepStrictEqual", "equals"})
_ASSERT_TRUE = frozenset({"ok", "isTrue", "true"})
_ASSERT_FALSE = frozenset({"isFalse", "false"})
_ASSERT_NOT_NONE = frozenset({"isNotNull", "isDefined", "exists", "isNotNil"})
SKIP_METHODS = frozenset({"skip", "fixme", "fail"})
_SKIP_RECEIVERS = frozenset({"test", "testInfo"})
_FALSY_LITERALS = frozenset({"false", "null", "undefined", "0"})


def text(node: Node | None) -> str:
    return node.text.decode("utf-8") if node is not None and node.text is not None else ""


def descendants(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def call_args(call: Node) -> list[Node]:
    arg_list = call.child_by_field_name("arguments")
    if arg_list is None or arg_list.type != "arguments":  # tagged template: `fn\`...\``
        return []
    return [c for c in arg_list.children if c.is_named and c.type != "comment"]


def is_function(node: Node) -> bool:
    return node.type in FUNCTION_NODES


def _is_literal(node: Node) -> bool:
    if node.type == "template_string":
        return not any(c.type == "template_substitution" for c in node.children)
    return node.type in _LITERALS or text(node) == "undefined"


def documented(value: Node | None) -> bool:
    """A reason counts when it is non-blank text, or an expression we cannot judge (a constant)."""
    if value is None or value.type == "null" or text(value) == "undefined":
        return False
    if value.type in ("string", "template_string"):
        return bool(text(value)[1:-1].strip())
    return True


def _property(member: Node) -> str:
    return text(member.child_by_field_name("property"))


def _is_expect_root(call: Node) -> bool:
    fn = call.child_by_field_name("function")
    if fn is None:
        return False
    if fn.type == "identifier":
        return text(fn) == "expect"
    return (
        fn.type == "member_expression"
        and text(fn.child_by_field_name("object")) == "expect"
        and _property(fn) in ("soft", "poll")
    )


def _classify_expect(call: Node) -> AssertionKind | None:
    """Follow `expect(x).not.toBe(y)` outwards. None: not an assertion (no matcher)."""
    args = call_args(call)
    subject = args[0] if args else None
    mods: list[str] = []
    matcher: str | None = None
    matcher_args: list[Node] = []
    current = call
    while (parent := current.parent) is not None:
        if parent.type == "member_expression" and parent.child_by_field_name("object") == current:
            mods.append(_property(parent))
        elif parent.type == "call_expression" and parent.child_by_field_name("function") == current:
            if current.type == "member_expression":
                matcher, matcher_args = _property(current), call_args(parent)
        else:
            break
        current = parent
    if not mods:
        return None
    negated = "not" in mods
    if matcher is None:  # chai property style: expect(x).to.be.true
        return "other"
    if subject is not None and not negated:
        st = text(subject)
        if matcher == "toBeTruthy" and st == "true":
            return "constant"
        if matcher == "toBeFalsy" and st in _FALSY_LITERALS:
            return "constant"
        if matcher in _EQUALITY and matcher_args:
            other = matcher_args[0]
            if text(other) == st:
                same_literal = _is_literal(subject) and _is_literal(other)
                return "constant" if same_literal else "self_compare"
    if (matcher == "toBeDefined" and not negated) or (
        negated and matcher in ("toBeNull", "toBeUndefined")
    ):
        return "not_none"
    return "other"


def _assert_method(call: Node) -> str | None:
    """`assert(x)` -> "ok"; `assert.equal(..)` / `chai.assert.equal(..)` -> "equal"."""
    fn = call.child_by_field_name("function")
    if fn is None:
        return None
    if fn.type == "identifier":
        return "ok" if text(fn) == "assert" else None
    if fn.type == "member_expression":
        receiver = text(fn.child_by_field_name("object")).rsplit(".", 1)[-1]
        return _property(fn) if receiver == "assert" else None
    return None


def _classify_assert(method: str, args: list[Node]) -> AssertionKind:
    first = text(args[0]) if args else ""
    if method in _ASSERT_TRUE and first == "true":
        return "constant"
    if method in _ASSERT_FALSE and first == "false":
        return "constant"
    if method in _ASSERT_NOT_NONE:
        return "not_none"
    if method in _ASSERT_EQUALITY and len(args) >= 2 and text(args[0]) == text(args[1]):
        return "constant" if _is_literal(args[0]) and _is_literal(args[1]) else "self_compare"
    return "other"


def skip_call(call: Node) -> tuple[str, list[Node]] | None:
    """`test.skip(...)` / `testInfo.fixme(...)` -> (method, args); anything else -> None."""
    fn = call.child_by_field_name("function")
    if fn is None or fn.type != "member_expression" or _property(fn) not in SKIP_METHODS:
        return None
    receiver = text(fn.child_by_field_name("object")).rsplit(".", 1)[-1]
    return (_property(fn), call_args(call)) if receiver in _SKIP_RECEIVERS else None


def extract_facts(fn: Node) -> TestFacts:
    """`fn`: the test callback (arrow function / function expression)."""
    assertions: list[AssertionInfo] = []
    skips: list[SkipInfo] = []
    body = fn.child_by_field_name("body")  # statement_block or `=> expression`
    for node in descendants(body) if body is not None else ():
        if node.type != "call_expression":
            continue
        line = node.start_point[0] + 1
        if _is_expect_root(node):
            kind = _classify_expect(node)
            if kind is not None:
                assertions.append(AssertionInfo(line, kind))
            continue
        if (method := _assert_method(node)) is not None:
            assertions.append(AssertionInfo(line, _classify_assert(method, call_args(node))))
            continue
        if (skip := skip_call(node)) is not None:
            method, args = skip
            fn_node = node.child_by_field_name("function")
            receiver = text(fn_node.child_by_field_name("object") if fn_node else None)
            reason = args[1] if len(args) > 1 else None
            skips.append(SkipInfo(line, f"{receiver}.{method}()", documented(reason)))
    assertions.sort(key=lambda a: a.line)
    return TestFacts(assertions=assertions, skips=skips)

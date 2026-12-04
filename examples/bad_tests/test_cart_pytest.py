"""Intentionally bad tests: the demo target for TQF.

Expected findings are noted per test. Tests marked OK must produce none.
"""

from unittest import mock

import pytest
from shop import Cart


def test_add_runs():  # TQ001: exercises code, checks nothing
    cart = Cart()
    cart.add("book", 10.0)


def test_total_always_passes():  # TQ002: constant assertion
    cart = Cart()
    cart.add("book", 10.0)
    cart.total()
    assert True


def test_total_not_none():  # TQ002: only `is not None`
    cart = Cart()
    cart.add("book", 10.0)
    assert cart.total() is not None


def test_total_equals_itself():  # TQ002: compares value with itself
    cart = Cart()
    cart.add("book", 10.0)
    assert cart.total() == cart.total()


@pytest.mark.skip
def test_discount_skipped():  # TQ004: skip without reason
    assert Cart().total(0.1) == 9.0


@pytest.mark.xfail
def test_negative_price_xfail():  # TQ004: xfail without reason
    cart = Cart()
    cart.add("book", -1.0)
    assert cart.total() >= 0


def test_skip_in_body():  # TQ004: pytest.skip() without reason
    pytest.skip()
    assert Cart().total() == 0


class TestSkipReasons:
    @pytest.mark.skipif(True, reason="")  # TQ004: empty reason
    def test_blank_reason(self):
        assert Cart().items == []


def test_total_sums_items():  # OK
    cart = Cart()
    cart.add("book", 10.0)
    cart.add("pen", 2.5)
    assert cart.total() == 12.5


def test_discount_applied():  # OK
    cart = Cart()
    cart.add("book", 10.0)
    assert cart.total(discount=0.1) == pytest.approx(9.0)


def test_empty_cart_raises():  # OK: pytest.raises counts as a check
    with pytest.raises(ValueError):
        Cart().total()


def test_mock_called():  # OK: mock assertion
    notifier = mock.Mock()
    notifier.send("done")
    notifier.send.assert_called_once_with("done")


@pytest.mark.skip(reason="waiting for coupon API, see ISSUE-42")
def test_coupon():  # OK: documented skip
    assert Cart().total() == 0


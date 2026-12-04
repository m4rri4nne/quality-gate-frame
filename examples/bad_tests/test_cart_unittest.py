"""Intentionally bad unittest-style tests."""

import unittest

from shop import Cart


class CartTests(unittest.TestCase):
    def test_add_no_check(self):  # TQ001
        Cart().add("book", 1.0)

    def test_assert_true_true(self):  # TQ002
        self.assertTrue(True)

    @unittest.skip
    def test_skipped(self):  # TQ004
        self.assertEqual(Cart().items, [])

    @unittest.expectedFailure
    def test_known_bug(self):  # TQ004: expectedFailure cannot carry a reason
        self.assertEqual(1, 2)

    def test_total(self):  # OK
        cart = Cart()
        cart.add("book", 10.0)
        self.assertEqual(cart.total(), 10.0)

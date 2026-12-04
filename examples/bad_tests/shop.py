"""Tiny code under test for the intentionally bad example tests."""


class Cart:
    def __init__(self) -> None:
        self.items: list[tuple[str, float]] = []

    def add(self, name: str, price: float) -> None:
        self.items.append((name, price))

    def total(self, discount: float = 0.0) -> float:
        if not self.items:
            raise ValueError("empty cart")
        return sum(price for _, price in self.items) * (1 - discount)

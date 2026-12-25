class OutOfStock(Exception):
    pass


class Stock:
    """How many pieces the shop has, and how many are taken by carts and orders."""

    def __init__(self, delivered: dict[str, int]) -> None:
        self.delivered = dict(delivered)
        self.taken = dict.fromkeys(delivered, 0)

    def left(self, name: str) -> int:
        return self.delivered.get(name, 0) - self.taken.get(name, 0)

    def reserve(self, name: str, quantity: int) -> None:
        if quantity > self.left(name):
            raise OutOfStock(f"Not enough in stock: {name}")
        self.taken[name] += quantity

    def release(self, name: str, quantity: int) -> None:
        self.taken[name] -= quantity

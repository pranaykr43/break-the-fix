from shop.coupons import is_valid_coupon
from shop.models import Item


class Cart:
    def __init__(self) -> None:
        self.items: list[Item] = []
        self.coupon_code: str | None = None

    def add(self, name: str, unit_price_cents: int, quantity: int = 1) -> None:
        for item in self.items:
            if item.name == name:
                item.quantity += quantity
                return
        self.items.append(Item(name, unit_price_cents, quantity))

    def remove(self, name: str) -> None:
        self.items = [item for item in self.items if item.name != name]

    def apply_coupon(self, code: str) -> None:
        if not is_valid_coupon(code):
            raise ValueError(f"Unknown coupon: {code}")
        self.coupon_code = code

    def remove_coupon(self) -> None:
        self.coupon_code = None

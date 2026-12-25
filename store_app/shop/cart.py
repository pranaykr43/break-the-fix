from datetime import datetime

from shop.coupons import find_coupon
from shop.models import Coupon, Line
from shop.prices import PriceList
from shop.stock import Stock


class Cart:
    def __init__(self, stock: Stock, prices: PriceList) -> None:
        self.stock = stock
        self.prices = prices
        self.lines: list[Line] = []
        self.coupon: Coupon | None = None

    def _find(self, name: str) -> Line | None:
        return next((line for line in self.lines if line.name == name), None)

    def add(self, name: str, quantity: int = 1) -> None:
        if quantity < 1:
            raise ValueError("Add at least one piece.")
        self.stock.reserve(name, quantity)
        line = self._find(name)
        if line:
            line.quantity += quantity
        else:
            self.lines.append(Line(name, quantity))

    def set_quantity(self, name: str, quantity: int) -> None:
        line = self._find(name)
        if line is None or quantity < 0:
            raise ValueError(f"Cannot set {name} to {quantity}.")
        if quantity > line.quantity:
            self.stock.reserve(name, quantity - line.quantity)
        else:
            self.stock.release(name, line.quantity - quantity)
        line.quantity = quantity
        self.lines = [line for line in self.lines if line.quantity]

    def remove(self, name: str) -> None:
        self.set_quantity(name, 0)

    def empty(self) -> None:
        for line in self.lines:
            self.stock.release(line.name, line.quantity)
        self.lines = []

    def apply_coupon(self, code: str, now: datetime) -> None:
        self.coupon = find_coupon(code, now)

    def remove_coupon(self) -> None:
        self.coupon = None

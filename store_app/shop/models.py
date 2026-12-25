from dataclasses import dataclass, field
from datetime import date


@dataclass
class Line:
    """One item in a cart or an order."""

    name: str
    quantity: int


@dataclass(frozen=True)
class Coupon:
    code: str
    amount_off_cents: int
    last_day: date


@dataclass
class Order:
    """A finished order. Money is whole cents."""

    lines: list[Line]
    paid_cents: dict[str, int]  # for each item, after the coupon
    shipping_cents: int
    refunded_pieces: dict[str, int] = field(default_factory=dict)

    @property
    def goods_cents(self) -> int:
        return sum(self.paid_cents.values())

    @property
    def total_cents(self) -> int:
        return self.goods_cents + self.shipping_cents

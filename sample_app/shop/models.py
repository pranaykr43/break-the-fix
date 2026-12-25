from dataclasses import dataclass


@dataclass
class Item:
    """One line in a cart. Prices are whole cents to avoid rounding errors."""

    name: str
    unit_price_cents: int
    quantity: int = 1

    @property
    def line_total_cents(self) -> int:
        return self.unit_price_cents * self.quantity

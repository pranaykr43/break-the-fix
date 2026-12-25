BULK_FROM = 10


class PriceList:
    """Each item has a normal price and a bulk price, in cents."""

    def __init__(self, prices: dict[str, tuple[int, int]]) -> None:
        self._prices = dict(prices)
        self._seen = {}  # prices already looked up, because pages ask for them often

    def set_price(self, name: str, normal: int, bulk: int) -> None:
        self._prices[name] = (normal, bulk)
        self._seen.clear()

    def price_for(self, name: str, quantity: int) -> int:
        """The price of one piece when buying this many."""
        is_bulk = quantity >= BULK_FROM
        key = (name, is_bulk)
        if key not in self._seen:
            normal, bulk = self._prices[name]
            self._seen[key] = bulk if is_bulk else normal
        return self._seen[key]

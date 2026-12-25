from shop.models import Item

PERCENT_OFF = {
    "SAVE10": 10,
    "HALF": 50,
}


def is_valid_coupon(code: str) -> bool:
    return code in PERCENT_OFF


def discounted_items(items: list[Item], code: str) -> list[Item]:
    """Return the items with the coupon's percentage taken off each price."""
    percent = PERCENT_OFF[code]
    for item in items:
        item.unit_price_cents = item.unit_price_cents * (100 - percent) // 100
    return items

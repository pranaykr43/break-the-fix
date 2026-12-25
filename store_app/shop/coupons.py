from datetime import date, datetime

from shop.models import Coupon

COUPONS = {
    "TENOFF": Coupon("TENOFF", 1000, date(2026, 12, 31)),
    "FIVEOFF": Coupon("FIVEOFF", 500, date(2027, 6, 30)),
}


def find_coupon(code: str, now: datetime) -> Coupon:
    if code not in COUPONS:
        raise ValueError(f"Unknown coupon: {code}")
    coupon = COUPONS[code]
    check_not_expired(coupon, now)
    return coupon


def check_not_expired(coupon: Coupon, now: datetime) -> None:
    if now.date() > coupon.last_day:
        raise ValueError(f"Coupon has expired: {coupon.code}")


def share_discount(prices: dict[str, int], amount_off: int) -> dict[str, int]:
    """Take the discount off the items, shared by price, without losing a cent."""
    goods = sum(prices.values())
    amount_off = min(amount_off, goods)
    paid, seen, given = {}, 0, 0
    for name, price in prices.items():
        seen += price
        share = amount_off * seen // goods - given if goods else 0
        given += share
        paid[name] = price - share
    return paid

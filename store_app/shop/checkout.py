from datetime import datetime

from shop.cart import Cart
from shop.coupons import check_not_expired, share_discount
from shop.models import Order

SHIPPING_CENTS = 499
FREE_SHIPPING_FROM_CENTS = 5000


def price_per_item(cart: Cart) -> dict[str, int]:
    """What each item in the cart costs in total, after the coupon."""
    prices = {
        line.name: cart.prices.price_for(line.name, line.quantity) * line.quantity
        for line in cart.lines
    }
    return share_discount(prices, cart.coupon.amount_off_cents) if cart.coupon else prices


def order_summary(cart: Cart) -> dict[str, int]:
    """Build the numbers shown on the checkout page."""
    goods = sum(price_per_item(cart).values())
    shipping = 0 if not cart.lines or goods >= FREE_SHIPPING_FROM_CENTS else SHIPPING_CENTS
    return {"goods_cents": goods, "shipping_cents": shipping, "total_cents": goods + shipping}


def place_order(cart: Cart, now: datetime) -> Order:
    """The customer pays. The order takes over the lines, and the cart starts empty again."""
    if not cart.lines:
        raise ValueError("The cart is empty.")
    if cart.coupon:
        check_not_expired(cart.coupon, now)
    order = Order(cart.lines, price_per_item(cart), order_summary(cart)["shipping_cents"])
    cart.lines = []
    cart.coupon = None
    return order

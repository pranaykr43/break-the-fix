from shop.cart import Cart
from shop.coupons import discounted_items

SHIPPING_CENTS = 499
FREE_SHIPPING_FROM_CENTS = 5000


def order_summary(cart: Cart) -> dict[str, int]:
    """Build the numbers shown on the checkout page."""
    items = cart.items
    if cart.coupon_code:
        items = discounted_items(items, cart.coupon_code)

    goods = sum(item.line_total_cents for item in items)
    shipping = 0 if not items or goods >= FREE_SHIPPING_FROM_CENTS else SHIPPING_CENTS

    return {
        "goods_cents": goods,
        "shipping_cents": shipping,
        "total_cents": goods + shipping,
    }

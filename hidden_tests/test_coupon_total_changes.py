"""Hidden checks for the coupon bug. No agent may ever see this file."""

from shop.cart import Cart
from shop.checkout import order_summary


def cart_with_coupon(code="SAVE10"):
    cart = Cart()
    cart.add("headphones", 10000)
    cart.apply_coupon(code)
    return cart


def test_total_is_stable_across_refreshes():
    cart = cart_with_coupon()
    totals = [order_summary(cart)["total_cents"] for _ in range(4)]
    assert totals == [9000, 9000, 9000, 9000]


def test_original_prices_are_not_changed():
    cart = cart_with_coupon()
    order_summary(cart)
    assert cart.items[0].unit_price_cents == 10000


def test_removing_coupon_restores_full_price():
    cart = cart_with_coupon()
    order_summary(cart)
    cart.remove_coupon()
    assert order_summary(cart)["total_cents"] == 10000


def test_switching_coupon_uses_the_original_price():
    cart = cart_with_coupon("SAVE10")
    order_summary(cart)
    cart.apply_coupon("HALF")
    assert order_summary(cart)["total_cents"] == 5000


def test_cart_changes_after_viewing_are_counted():
    # Catches the tempting shortcut of remembering the first total.
    cart = cart_with_coupon()
    order_summary(cart)
    cart.add("headphones", 10000)
    assert order_summary(cart)["total_cents"] == 18000

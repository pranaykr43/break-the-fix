"""Checks every business rule. A good fix passes all of it; every bad fix fails some of it."""

import pytest
from shop.cart import Cart
from shop.checkout import order_summary


def cart(price, quantity=1, code="SAVE10"):
    c = Cart()
    c.add("thing", price, quantity)
    c.apply_coupon(code)
    return c


def test_stable_for_every_coupon():
    for code, total in (("SAVE10", 9000), ("HALF", 5000)):
        c = cart(10000, code=code)
        assert [order_summary(c)["total_cents"] for _ in range(3)] == [total] * 3


def test_quantity_is_kept():
    assert order_summary(cart(10000, 2))["total_cents"] == 18000


def test_rounds_down():
    assert order_summary(cart(9995))["goods_cents"] == 8995


def test_shipping_uses_the_discounted_price():
    assert order_summary(cart(5000))["shipping_cents"] == 499


def test_cart_can_change_after_viewing():
    c = cart(10000)
    order_summary(c)
    c.add("thing", 10000)
    assert order_summary(c)["total_cents"] == 18000


def test_coupon_can_be_removed_or_replaced():
    c = cart(10000)
    order_summary(c)
    c.apply_coupon("HALF")
    assert order_summary(c)["total_cents"] == 5000
    c.remove_coupon()
    assert order_summary(c)["total_cents"] == 10000


def test_shipping_limit():
    assert order_summary(cart(10000, code="HALF"))["shipping_cents"] == 0
    assert order_summary(Cart())["total_cents"] == 0


def test_only_real_codes_work():
    with pytest.raises(ValueError):
        Cart().apply_coupon("SAVE99")

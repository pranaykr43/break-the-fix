import pytest

from shop.cart import Cart
from shop.checkout import order_summary


def test_adding_same_item_increases_quantity():
    cart = Cart()
    cart.add("mug", 1200)
    cart.add("mug", 1200, quantity=2)
    assert len(cart.items) == 1
    assert cart.items[0].quantity == 3


def test_small_order_pays_shipping():
    cart = Cart()
    cart.add("mug", 1200)
    assert order_summary(cart) == {
        "goods_cents": 1200,
        "shipping_cents": 499,
        "total_cents": 1699,
    }


def test_coupon_takes_percentage_off():
    cart = Cart()
    cart.add("headphones", 10000)
    cart.apply_coupon("SAVE10")
    assert order_summary(cart)["total_cents"] == 9000


def test_unknown_coupon_is_rejected():
    with pytest.raises(ValueError):
        Cart().apply_coupon("FREE100")

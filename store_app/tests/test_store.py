from datetime import datetime

import pytest

from shop.cart import Cart
from shop.checkout import order_summary, place_order
from shop.orders import order_again, receipt, refund
from shop.prices import PriceList
from shop.stock import OutOfStock, Stock

NOW = datetime(2026, 12, 1, 12, 0)


@pytest.fixture
def stock():
    return Stock({"mug": 30, "headphones": 5})


@pytest.fixture
def prices():
    return PriceList({"mug": (1000, 800), "headphones": (6000, 5500)})


@pytest.fixture
def cart(stock, prices):
    return Cart(stock, prices)


def test_small_order_pays_shipping(cart):
    cart.add("mug")
    assert order_summary(cart) == {"goods_cents": 1000, "shipping_cents": 499, "total_cents": 1499}


def test_bulk_price(cart):
    cart.add("mug", 20)
    assert order_summary(cart)["goods_cents"] == 16000


def test_coupon_takes_amount_off(cart):
    cart.add("headphones")
    cart.apply_coupon("TENOFF", NOW)
    assert order_summary(cart)["total_cents"] == 5000


def test_unknown_coupon_is_refused(cart):
    with pytest.raises(ValueError):
        cart.apply_coupon("FREE", NOW)


def test_cannot_take_more_than_the_stock(cart):
    with pytest.raises(OutOfStock):
        cart.add("headphones", 6)


def test_removed_pieces_are_available_again(cart, stock):
    cart.add("headphones", 5)
    cart.remove("headphones")
    assert stock.left("headphones") == 5


def test_refund_pays_back_the_price(cart):
    cart.add("mug", 2)
    order = place_order(cart, NOW)
    assert refund(order, "mug") == 1000


def test_order_again_has_the_same_items(cart, stock, prices):
    cart.add("mug", 2)
    order = place_order(cart, NOW)
    again = order_again(order, stock, prices)
    assert [(line.name, line.quantity) for line in again.lines] == [("mug", 2)]
    assert receipt(order).startswith("2 x mug: 2000")

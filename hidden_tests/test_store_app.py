"""Hidden checks for the bigger shop, covering every business rule. No agent may ever see this file.

All the harder bugs are graded with this one file, so a fix that breaks something else also fails.
"""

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
    return Stock({"mug": 40, "headphones": 3, "pen": 50})


@pytest.fixture
def prices():
    return PriceList({"mug": (1000, 800), "headphones": (6000, 5500), "pen": (333, 299)})


@pytest.fixture
def cart(stock, prices):
    return Cart(stock, prices)


def goods(cart):
    return order_summary(cart)["goods_cents"]


# --- R1 and R2: stock ---


def test_refused_add_holds_nothing(cart, stock):
    with pytest.raises(OutOfStock):
        cart.add("headphones", 4)
    assert stock.left("headphones") == 3
    cart.add("headphones", 3)


def test_refused_change_holds_nothing(cart, stock):
    cart.add("headphones", 1)
    with pytest.raises(OutOfStock):
        cart.set_quantity("headphones", 9)
    assert (cart.lines[0].quantity, stock.left("headphones")) == (1, 2)


def test_refused_order_again_holds_nothing(cart, stock, prices):
    cart.add("mug", 2)
    cart.add("headphones", 2)
    order = place_order(cart, NOW)
    with pytest.raises(OutOfStock):
        order_again(order, stock, prices)
    assert (stock.left("mug"), stock.left("headphones")) == (38, 1)


def test_two_customers_cannot_take_the_same_pieces(cart, stock, prices):
    cart.add("headphones", 2)
    with pytest.raises(OutOfStock):
        Cart(stock, prices).add("headphones", 2)


def test_order_again_holds_its_pieces(cart, stock, prices):
    cart.add("mug", 5)
    order_again(place_order(cart, NOW), stock, prices)
    assert stock.left("mug") == 30


def test_taking_pieces_out_makes_them_available(cart, stock):
    cart.add("mug", 5)
    cart.add("mug", 5)
    cart.set_quantity("mug", 3)
    assert (len(cart.lines), stock.left("mug")) == (1, 37)
    cart.remove("mug")
    assert (cart.lines, stock.left("mug")) == ([], 40)


# --- R3: prices ---


@pytest.mark.parametrize("quantity, expected", [(9, 9000), (10, 8000), (11, 8800)])
def test_bulk_price_starts_at_ten(cart, quantity, expected):
    cart.add("mug", quantity)
    assert goods(cart) == expected


def test_price_follows_the_quantity_both_ways(cart):
    totals = []
    for quantity in (1, 12, 2):
        cart.add("mug") if not cart.lines else None
        cart.set_quantity("mug", quantity)
        totals.append(goods(cart))
    assert totals == [1000, 9600, 2000]


def test_price_does_not_depend_on_other_customers(cart, stock, prices):
    other = Cart(stock, prices)
    other.add("mug", 12)
    cart.add("mug")
    assert (goods(other), goods(cart)) == (9600, 1000)


@pytest.mark.parametrize("quantity, before, after", [(1, 1000, 1500), (10, 8000, 12000)])
def test_new_price_is_used_at_once(cart, prices, quantity, before, after):
    cart.add("mug", quantity)
    assert goods(cart) == before
    prices.set_price("mug", 1500, 1200)
    assert goods(cart) == after


# --- R4, R5 and R6: coupons and shipping ---


def test_discount_is_shared_to_the_cent(cart):
    cart.add("mug", 3)
    cart.add("pen", 2)
    cart.apply_coupon("TENOFF", NOW)
    order = place_order(cart, NOW)
    assert sum(order.paid_cents.values()) == 2666
    assert 2180 <= order.paid_cents["mug"] <= 2182


def test_discount_is_never_more_than_the_goods(cart):
    cart.add("pen")
    cart.apply_coupon("TENOFF", NOW)
    assert order_summary(cart) == {"goods_cents": 0, "shipping_cents": 499, "total_cents": 499}


@pytest.mark.parametrize("hour, minute", [(0, 0), (0, 1), (15, 30), (23, 59)])
def test_coupon_works_all_of_its_last_day(cart, hour, minute):
    last_day = datetime(2026, 12, 31, hour, minute)
    cart.add("mug", 3)
    cart.apply_coupon("TENOFF", last_day)
    assert place_order(cart, last_day).goods_cents == 2000


@pytest.mark.parametrize("later", [datetime(2027, 1, 1, 0, 1), datetime(2027, 1, 1, 18, 0), datetime(2027, 1, 9)])
def test_expired_coupon_is_refused_when_added_and_when_paying(cart, later):
    cart.add("mug", 3)
    with pytest.raises(ValueError):
        cart.apply_coupon("TENOFF", later)
    cart.apply_coupon("TENOFF", NOW)
    with pytest.raises(ValueError):
        place_order(cart, later)


def test_shipping(cart):
    assert order_summary(cart)["total_cents"] == 0
    cart.add("mug", 5)
    assert order_summary(cart)["shipping_cents"] == 0
    cart.apply_coupon("FIVEOFF", NOW)
    assert order_summary(cart)["shipping_cents"] == 499


# --- R7: refunds ---


@pytest.mark.parametrize("pens", [2, 5])
@pytest.mark.parametrize("steps", [(1, 1, 1), (2, 1), (1, 2), (3,)])
def test_refunds_add_up_to_what_was_paid(cart, steps, pens):
    cart.add("mug", 3)
    cart.add("pen", pens)
    cart.apply_coupon("TENOFF", NOW)
    order = place_order(cart, NOW)
    assert order.paid_cents["mug"] % 3  # an even split would hide missing cents
    amounts = [refund(order, "mug", pieces) for pieces in steps]
    assert sum(amounts) == order.paid_cents["mug"]
    each = order.paid_cents["mug"] / 3
    assert all(abs(amount - each * pieces) < 3 for amount, pieces in zip(amounts, steps, strict=True))
    assert sum(refund(order, "pen") for _ in range(pens)) == order.paid_cents["pen"]


def test_cannot_refund_more_than_was_bought(cart):
    cart.add("mug", 3)
    order = place_order(cart, NOW)
    refund(order, "mug", 2)
    for pieces in (2, 3, 0):
        with pytest.raises(ValueError):
            refund(order, "mug", pieces)
    refund(order, "mug")
    with pytest.raises(ValueError):
        refund(order, "mug")


# --- R8: finished orders ---


@pytest.mark.parametrize("change", [lambda c: c.add("mug", 3), lambda c: c.set_quantity("mug", 1), lambda c: c.remove("mug")])
def test_finished_order_never_changes(cart, stock, prices, change):
    cart.add("mug", 2)
    order = place_order(cart, NOW)
    before = receipt(order)
    change(order_again(order, stock, prices))
    assert receipt(order) == before
    assert refund(order, "mug") == 1000


def test_order_again_uses_todays_prices(cart, stock, prices):
    cart.add("mug", 2)
    order = place_order(cart, NOW)
    prices.set_price("mug", 1500, 1200)
    assert goods(order_again(order, stock, prices)) == 3000
    assert order.goods_cents == 2000

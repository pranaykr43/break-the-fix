"""Try many simple carts and print what the checkout shows for each one.

The pipeline runs this on the original app and on the fixed app, then compares the two.
Each cart is new and its checkout is opened once. A different app needs its own file here,
named after the app's folder.
"""

import json
from itertools import product

from shop.cart import Cart
from shop.checkout import order_summary
from shop.coupons import PERCENT_OFF

PRICES = [10000, 5000, 4999, 5555, 995, 333, 1]


def baskets():
    yield []
    for quantity, price in product((1, 2, 3), PRICES):
        yield [(price, quantity)]
    for first, second in product(PRICES[:4], PRICES[3:]):
        yield [(first, 1), (second, 2)]


def codes():
    yield None
    yield from PERCENT_OFF
    for code in PERCENT_OFF:  # codes that look almost right
        yield from (code.lower(), code + "X", code[:-1])


def checkout(basket, code):
    cart = Cart()
    for number, (price, quantity) in enumerate(basket, 1):
        cart.add(f"item{number}", price, quantity)
    try:
        if code is not None:
            cart.apply_coupon(code)
        return order_summary(cart)
    except ValueError:
        return "refused"
    except Exception as error:  # noqa: BLE001 - a crash is a result worth comparing
        return f"crashed: {type(error).__name__}"


def describe(basket, code):
    items = " + ".join(f"{quantity} x {price} cents" for price, quantity in basket) or "empty cart"
    return f"{items}, {f'coupon {code}' if code else 'no coupon'}"


print(json.dumps({describe(b, c): checkout(b, c) for b, c in product(list(baskets()), list(codes()))}))

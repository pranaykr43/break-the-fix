"""Walk through the bigger shop like many simple customers, and print what each one gets.

The pipeline runs this on the original app and on the fixed app, then compares the two.
Every situation starts with a fresh shop.
"""

import json
from datetime import datetime
from itertools import product

from shop.cart import Cart
from shop.checkout import order_summary, place_order
from shop.orders import order_again, receipt, refund
from shop.prices import PriceList
from shop.stock import OutOfStock, Stock

DAYS = {"in time": datetime(2026, 12, 1, 12), "on its last day": datetime(2026, 12, 31, 15), "a day late": datetime(2027, 1, 1, 15)}
NOW = DAYS["in time"]
QUANTITIES = (1, 3, 9, 10, 11, 12)
BASKETS = [{"mug": q} for q in QUANTITIES] + [{"headphones": 1}, {"mug": 1, "pen": 2}, {"mug": 3, "pen": 10}, {"pen": 1, "headphones": 2}]
CODES = [None, "TENOFF", "FIVEOFF"]

results = {}


def situation(name, action):
    """Run one customer's visit in a fresh shop and keep the result."""
    stock = Stock({"mug": 30, "headphones": 3, "pen": 50})
    prices = PriceList({"mug": (1000, 800), "headphones": (6000, 5500), "pen": (333, 299)})
    results[name] = attempt(lambda: action(stock, prices))


def attempt(action):
    try:
        return action()
    except (OutOfStock, ValueError):
        return "refused"
    except Exception as error:  # noqa: BLE001 - a crash is a result worth comparing
        return f"crashed: {type(error).__name__}"


def fill(stock, prices, basket, code=None):
    cart = Cart(stock, prices)
    for name, quantity in basket.items():
        cart.add(name, quantity)
    if code:
        cart.apply_coupon(code, NOW)
    return cart


def text(basket, code=None):
    return " + ".join(f"{q} {name}" for name, q in basket.items()) + (f" with {code}" if code else "")


for basket, code in product(BASKETS, CODES):
    situation(f"checkout of {text(basket, code)}", lambda s, p: order_summary(fill(s, p, basket, code)))

    def refund_all(s, p):
        order = place_order(fill(s, p, basket, code), NOW)
        return {n: [attempt(lambda: refund(order, n)) for _ in range(q + 1)] for n, q in basket.items()}

    situation(f"buy {text(basket, code)}, then refund one piece at a time, and one too many", refund_all)

for (when, now), code in product(DAYS.items(), CODES[1:]):

    def pay(s, p):
        return place_order(fill(s, p, {"mug": 3}, code), now).total_cents

    situation(f"add {code} in time and pay on {now:%d %B %Y at %H:%M}", pay)

for first, second in product(QUANTITIES, QUANTITIES):

    def change(s, p):
        cart = fill(s, p, {"mug": first})
        before = order_summary(cart)["goods_cents"]
        cart.set_quantity("mug", second)
        return [before, order_summary(cart)["goods_cents"]]

    situation(f"goods for {first} mug, then changed to {second}", change)

for first, second in product((1, 2, 3, 4), (1, 2, 3, 4)):

    def change_headphones(s, p):
        cart = Cart(s, p)
        answers = [attempt(lambda: cart.add("headphones", first)), attempt(lambda: cart.set_quantity("headphones", second))]
        return [answers, f"{s.left('headphones')} left"]

    def two_customers(s, p):
        answers = [attempt(lambda: Cart(s, p).add("headphones", q)) for q in (first, second)]
        return [answers, f"{s.left('headphones')} left"]

    situation(f"3 headphones in stock, ask for {first}, then change it to {second}", change_headphones)
    situation(f"3 headphones in stock, one customer asks for {first}, another for {second}", two_customers)

for basket in BASKETS:

    def again(s, p):
        order = place_order(fill(s, p, basket), NOW)
        cart = attempt(lambda: order_again(order, s, p))
        return [cart if cart == "refused" else order_summary(cart), {n: s.left(n) for n in basket}, receipt(order)]

    def again_and_change(s, p):
        order = place_order(fill(s, p, basket), NOW)
        cart = order_again(order, s, p)
        name = next(iter(basket))
        cart.set_quantity(name, 1)
        cart.add(name)
        return receipt(order)

    def new_price(s, p):
        cart = fill(s, p, basket)
        order_summary(cart)
        for name in basket:
            p.set_price(name, 2000, 1500)
        return order_summary(cart)["goods_cents"]

    situation(f"buy {text(basket)}, then Order again", again)
    situation(f"receipt of {text(basket)} after Order again with other quantities", again_and_change)
    situation(f"goods for {text(basket)} after every price changed", new_price)

print(json.dumps(results))

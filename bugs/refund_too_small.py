"""Why it is hard: the complaint blames refunds, but the refund code is fine. "Order again" shares its lines."""

from pipeline.schemas import Reproduction

HEALTHY = "            cart.add(line.name, line.quantity)\n"
BUGGY = """            stock.reserve(line.name, line.quantity)
            cart.lines.append(line)
"""
FILE = "shop/orders.py"

PLANT = [(FILE, HEALTHY, BUGGY)]

TICKET = Reproduction(
    problem_statement="A refund is too small after the customer used Order again and changed the new cart.",
    input_case="Buy 2 mugs for $20.00, press Order again, add 3 mugs to the new cart, refund 1 mug of the first order.",
    actual_result="The refund is $4.00.",
    correct_result="The refund is $10.00.",
    rule_ids=["R7", "R8"],
    acceptance_criteria=["Adding pieces after Order again does not change refunds of the first order."],
    test_code="""from datetime import datetime

from shop.cart import Cart
from shop.checkout import place_order
from shop.orders import order_again, refund
from shop.prices import PriceList
from shop.stock import Stock


def test_refund_after_ordering_again():
    stock, prices = Stock({"mug": 30}), PriceList({"mug": (1000, 800)})
    cart = Cart(stock, prices)
    cart.add("mug", 2)
    order = place_order(cart, datetime(2026, 12, 1))
    order_again(order, stock, prices).add("mug", 3)
    assert refund(order, "mug") == 1000
""",
)

BAD = {
    # Only add() is safe now. Changing the quantity still rewrites the old order.
    "fixes_add_but_not_set_quantity": [
        (
            "shop/cart.py",
            "            line.quantity += quantity\n",
            "            self.lines[self.lines.index(line)] = Line(name, line.quantity + quantity)\n",
        )
    ],
    # Copies the lines, but the new cart no longer holds its pieces.
    "forgets_to_hold_stock": [
        (
            FILE,
            """    try:
        for line in order.lines:
            stock.reserve(line.name, line.quantity)
            cart.lines.append(line)
    except OutOfStock:
        cart.empty()
        raise
""",
            "    cart.lines = [Line(line.name, line.quantity) for line in order.lines]\n",
        ),
        (FILE, "from shop.models import Order\n", "from shop.models import Line, Order\n"),
        (FILE, "from shop.stock import OutOfStock, Stock\n", "from shop.stock import Stock\n"),
    ],
}

GOOD = {
    "copies_each_line": [
        (FILE, "            cart.lines.append(line)\n", "            cart.lines.append(replace(line))\n"),
        (FILE, "from shop.cart import Cart\n", "from dataclasses import replace\n\nfrom shop.cart import Cart\n"),
    ],
}

"""Why it is hard: rounding (the obvious fix, round(), pays back too much), and refunds come in steps."""

from pipeline.schemas import Reproduction

HEALTHY = "    amount = paid * (already + quantity) // bought - paid * already // bought\n"
BUGGY = "    amount = paid // bought * quantity\n"
CHECK = "    if quantity < 1 or already + quantity > bought:\n"
FILE = "shop/orders.py"

PLANT = [(FILE, HEALTHY, BUGGY)]

TICKET = Reproduction(
    problem_statement="Refunding every piece of an item pays back less than the customer paid.",
    input_case="3 mugs at $10.00 with coupon TENOFF, paid $20.00, refunded one at a time.",
    actual_result="$6.66 three times, $19.98 in total.",
    correct_result="The three refunds add up to $20.00.",
    rule_ids=["R7"],
    acceptance_criteria=["Refunding all pieces one at a time pays back exactly what was paid for them."],
    test_code="""from datetime import datetime

from shop.cart import Cart
from shop.checkout import place_order
from shop.orders import refund
from shop.prices import PriceList
from shop.stock import Stock


def test_refunds_add_up():
    now = datetime(2026, 12, 1)
    cart = Cart(Stock({"mug": 10}), PriceList({"mug": (1000, 800)}))
    cart.add("mug", 3)
    cart.apply_coupon("TENOFF", now)
    order = place_order(cart, now)
    assert sum(refund(order, "mug") for _ in range(3)) == 2000
""",
)

BAD = {
    # The last mug gets the rest of the WHOLE order, so with two items it pays back too much.
    "last_piece_gets_rest_of_order": [
        (
            FILE,
            BUGGY,
            BUGGY
            + """    if already + quantity == bought:
        amount = order.goods_cents - paid // bought * already
""",
        )
    ],
    # The cents are right, but the check forgets pieces that were already refunded.
    "refunds_the_same_piece_twice": [
        (FILE, CHECK, "    if not 1 <= quantity <= bought:\n"),
        (FILE, BUGGY, HEALTHY),
    ],
}

GOOD = {
    "last_piece_gets_rest_of_item": [
        (
            FILE,
            BUGGY,
            BUGGY
            + """    if already + quantity == bought:
        amount = paid - paid // bought * already
""",
        )
    ],
}

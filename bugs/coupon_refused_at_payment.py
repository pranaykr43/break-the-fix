"""Why it is hard: the date is checked in two places, and removing the wrong check looks like a fix."""

from pipeline.schemas import Reproduction

FILE = "shop/checkout.py"
HEALTHY = "    if cart.coupon:\n        check_not_expired(cart.coupon, now)\n"
CONDITION = "    if cart.coupon and now > datetime.combine(cart.coupon.last_day, time()):\n"
BUGGY = CONDITION + '        raise ValueError(f"Coupon has expired: {cart.coupon.code}")\n'

PLANT = [
    (FILE, HEALTHY, BUGGY),
    (FILE, "from datetime import datetime\n", "from datetime import datetime, time\n"),
    (FILE, "import check_not_expired, share_discount\n", "import share_discount\n"),
]
NO_TIME = (FILE, "from datetime import datetime, time\n", "from datetime import datetime\n")

TICKET = Reproduction(
    problem_statement="On its last day a coupon is accepted, but refused when the customer pays.",
    input_case="Apply TENOFF and pay on 31 December 2026 at 15:30. Its last day is 31 December 2026.",
    actual_result="Paying fails with: Coupon has expired.",
    correct_result="The order is placed with the discount.",
    rule_ids=["R5"],
    acceptance_criteria=["A customer can pay with a coupon in the afternoon of its last day."],
    test_code="""from datetime import datetime

from shop.cart import Cart
from shop.checkout import place_order
from shop.prices import PriceList
from shop.stock import Stock


def test_pay_on_the_last_day():
    now = datetime(2026, 12, 31, 15, 30)
    cart = Cart(Stock({"mug": 10}), PriceList({"mug": (1000, 800)}))
    cart.add("mug", 3)
    cart.apply_coupon("TENOFF", now)
    assert place_order(cart, now).goods_cents == 2000
""",
)

BAD = {
    # The complaint is solved, but a coupon added in time now works forever.
    "never_checks_when_paying": [(FILE, BUGGY, ""), NO_TIME],
    # Works on the last day, and on the day after it.
    "one_day_too_long": [
        (FILE, CONDITION, "    if cart.coupon and now.date() > cart.coupon.last_day + timedelta(days=1):\n"),
        (FILE, "from datetime import datetime, time\n", "from datetime import datetime, timedelta\n"),
    ],
}

GOOD = {
    "compares_days": [
        (FILE, CONDITION, "    if cart.coupon and now.date() > cart.coupon.last_day:\n"),
        NO_TIME,
    ],
}

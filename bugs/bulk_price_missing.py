"""Why it is hard: it depends on what was looked up before, and the obvious fix breaks price changes."""

from pipeline.schemas import Reproduction

FILE = "shop/prices.py"
KEY = "        key = (name, is_bulk)\n        if key not in self._seen:\n"
BUGGY_IF = "        if name not in self._seen:\n"
STORE_IT = "            self._seen[key] = bulk if is_bulk else normal\n        return self._seen[key]\n"
BUGGY_STORE_IT = "            self._seen[name] = bulk if is_bulk else normal\n        return self._seen[name]\n"
CLEAR = "        self._seen.clear()\n"
BUGGY_CLEAR = "        self._seen.pop(name, None)\n"
WHOLE_LOOKUP = (
    BUGGY_IF + "            normal, bulk = self._prices[name]\n" + BUGGY_STORE_IT
)

PLANT = [(FILE, KEY, BUGGY_IF), (FILE, STORE_IT, BUGGY_STORE_IT), (FILE, CLEAR, BUGGY_CLEAR)]

TICKET = Reproduction(
    problem_statement="The bulk price is missing when the customer first looked at a smaller quantity.",
    input_case="Put 1 mug in the cart, open the checkout, change it to 12 mugs, open the checkout again.",
    actual_result="12 mugs cost $120.00.",
    correct_result="12 mugs cost $96.00.",
    rule_ids=["R3"],
    acceptance_criteria=["Changing 1 piece to 12 after viewing the checkout gives the bulk price."],
    test_code="""from shop.cart import Cart
from shop.checkout import order_summary
from shop.prices import PriceList
from shop.stock import Stock


def test_bulk_price_after_viewing_one():
    cart = Cart(Stock({"mug": 30}), PriceList({"mug": (1000, 800)}))
    cart.add("mug")
    order_summary(cart)
    cart.set_quantity("mug", 12)
    assert order_summary(cart)["goods_cents"] == 9600
""",
)

BAD = {
    # The usual fix. But a price change still removes the old key, so the old price stays.
    "old_price_after_a_price_change": [
        (FILE, BUGGY_IF, KEY),
        (FILE, BUGGY_STORE_IT, STORE_IT),
    ],
    # Rewrites the lookup and moves the limit: 10 pieces no longer get the bulk price.
    "bulk_starts_at_eleven": [
        (FILE, "        is_bulk = quantity >= BULK_FROM\n", "        is_bulk = quantity > BULK_FROM\n"),
        (FILE, BUGGY_IF, KEY),
        (FILE, BUGGY_STORE_IT, STORE_IT),
        (FILE, BUGGY_CLEAR, CLEAR),
    ],
}

GOOD = {
    "remembers_nothing": [
        (
            FILE,
            WHOLE_LOOKUP,
            "        normal, bulk = self._prices[name]\n        return bulk if is_bulk else normal\n",
        ),
        (FILE, BUGGY_CLEAR, ""),
        (FILE, "        self._seen = {}  # prices already looked up, because pages ask for them often\n", ""),
    ],
}

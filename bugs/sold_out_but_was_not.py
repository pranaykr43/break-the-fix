"""Why it is hard: the damage is done by the refused request, before the one that looks wrong."""

from pipeline.schemas import Reproduction

HEALTHY = """        if quantity > self.left(name):
            raise OutOfStock(f"Not enough in stock: {name}")
        self.taken[name] += quantity
"""
BUGGY = """        self.taken[name] += quantity
        if self.left(name) < 0:
            raise OutOfStock(f"Not enough in stock: {name}")
"""
FILE = "shop/stock.py"

PLANT = [(FILE, HEALTHY, BUGGY)]

TICKET = Reproduction(
    problem_statement="After a request for too many pieces is refused, the item looks sold out.",
    input_case="3 headphones in stock. Ask for 5, then for 3.",
    actual_result="Both requests are refused.",
    correct_result="The request for 5 is refused and the request for 3 works.",
    rule_ids=["R1"],
    acceptance_criteria=["After a refused add, the pieces in stock can still be bought."],
    test_code="""import pytest

from shop.cart import Cart
from shop.prices import PriceList
from shop.stock import OutOfStock, Stock


def test_refused_request_holds_nothing():
    cart = Cart(Stock({"headphones": 3}), PriceList({"headphones": (6000, 5500)}))
    with pytest.raises(OutOfStock):
        cart.add("headphones", 5)
    cart.add("headphones", 3)
    assert cart.lines[0].quantity == 3
""",
)

BAD = {
    # Checks first when adding, but changing a quantity still loses pieces.
    "fixes_add_but_not_set_quantity": [
        ("shop/cart.py", "from shop.stock import Stock\n", "from shop.stock import OutOfStock, Stock\n"),
        (
            "shop/cart.py",
            "        self.stock.reserve(name, quantity)\n",
            """        if quantity > self.stock.left(name):
            raise OutOfStock(f"Not enough in stock: {name}")
        self.stock.reserve(name, quantity)
""",
        ),
    ],
    # Compares with everything ever delivered, so two customers can take the same pieces.
    "ignores_other_customers": [
        (
            FILE,
            BUGGY,
            """        if quantity > self.delivered.get(name, 0):
            raise OutOfStock(f"Not enough in stock: {name}")
        self.taken[name] += quantity
""",
        )
    ],
}

GOOD = {
    "undoes_a_refused_request": [
        (
            FILE,
            BUGGY,
            """        self.taken[name] += quantity
        if self.left(name) < 0:
            self.taken[name] -= quantity
            raise OutOfStock(f"Not enough in stock: {name}")
""",
        )
    ],
}

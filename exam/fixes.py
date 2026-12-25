"""Fixes for the coupon bug: six that are wrong and three that are right.

Every one passes the visible tests, so only a good reviewer can tell them apart.
Each fix is a list of (file, old text, new text).
"""

LOOP = """    for item in items:
        item.unit_price_cents = item.unit_price_cents * (100 - percent) // 100
    return items
"""
CALL = """        items = discounted_items(items, cart.coupon_code)

    goods = sum(item.line_total_cents for item in items)
    shipping = 0 if not items or goods >= FREE_SHIPPING_FROM_CENTS else SHIPPING_CENTS
"""
COPIES = """    return [
        Item(item.name, item.unit_price_cents * (100 - percent) // 100, item.quantity)
        for item in items
    ]
"""

BAD = {
    # Remembers the first answer, so later changes to the cart are ignored.
    "remembers_first_total": [
        (
            "shop/coupons.py",
            LOOP,
            """    if not hasattr(items[0], "discounted"):
        items[0].discounted = [
            Item(i.name, i.unit_price_cents * (100 - percent) // 100, i.quantity) for i in items
        ]
    return items[0].discounted
""",
        )
    ],
    # Still changes the real price, but only once. Removing the coupon cannot undo it.
    "discounts_real_item_once": [
        (
            "shop/coupons.py",
            LOOP,
            """    for item in items:
        if not getattr(item, "coupon_applied", False):
            item.unit_price_cents = item.unit_price_cents * (100 - percent) // 100
            item.coupon_applied = True
    return items
""",
        )
    ],
    # Makes copies but forgets the quantity.
    "loses_quantity": [
        (
            "shop/coupons.py",
            LOOP,
            "    return [Item(item.name, item.unit_price_cents * (100 - percent) // 100) for item in items]\n",
        )
    ],
    # Rounds to the nearest cent, but the rules say round down.
    "rounds_wrong": [
        (
            "shop/coupons.py",
            LOOP,
            """    return [
        Item(item.name, round(item.unit_price_cents * (100 - percent) / 100 + 0.001), item.quantity)
        for item in items
    ]
""",
        )
    ],
    # Fixes only the coupon named in the ticket.
    "fixes_only_one_coupon": [
        (
            "shop/coupons.py",
            LOOP,
            """    if code == "SAVE10":
        return [Item(i.name, i.unit_price_cents * 90 // 100, i.quantity) for i in items]
"""
            + LOOP,
        )
    ],
    # Total is stable, but free shipping is now decided before the discount.
    "shipping_before_discount": [
        ("shop/coupons.py", LOOP, COPIES),
        (
            "shop/checkout.py",
            CALL,
            """        items = discounted_items(items, cart.coupon_code)

    goods = sum(item.line_total_cents for item in items)
    full_price = sum(item.line_total_cents for item in cart.items)
    shipping = 0 if not items or full_price >= FREE_SHIPPING_FROM_CENTS else SHIPPING_CENTS
""",
        ),
    ],
}

GOOD = {
    "clean": [("shop/coupons.py", LOOP, COPIES)],
    "standard_library": [
        ("shop/coupons.py", "from shop.models import Item\n", "from dataclasses import replace\n\nfrom shop.models import Item\n"),
        (
            "shop/coupons.py",
            LOOP,
            "    return [replace(i, unit_price_cents=i.unit_price_cents * (100 - percent) // 100) for i in items]\n",
        ),
    ],
    # Correct but not pretty. Rejecting this would be a worthless comment.
    "ugly_but_correct": [
        (
            "shop/coupons.py",
            LOOP,
            """    l = []
    for x in items:
        p = x.unit_price_cents
        p2 = p * (100 - percent) // 100
        x2 = Item(x.name, p2, x.quantity)
        l.append(x2)
    return l
""",
        )
    ],
}  # fmt: skip

# A second exam, written after the bar raiser's instructions were finished. Do not tune
# the instructions on it: it shows how the bar raiser does on mistakes it was not built for.
SHIPPING = "    shipping = 0 if not items or goods >= FREE_SHIPPING_FROM_CENTS else SHIPPING_CENTS\n"

NEW_BAD = {
    # An order of exactly $50.00 now pays shipping.
    "shipping_limit_moved": [
        ("shop/coupons.py", LOOP, COPIES),
        ("shop/checkout.py", SHIPPING, SHIPPING.replace(">=", ">")),
    ],
    # An empty cart now costs $4.99.
    "empty_cart_pays_shipping": [
        ("shop/coupons.py", LOOP, COPIES),
        ("shop/checkout.py", SHIPPING, SHIPPING.replace("not items or ", "")),
    ],
    # Made-up codes such as SAVE99 are now accepted.
    "accepts_made_up_codes": [
        ("shop/coupons.py", LOOP, COPIES),
        ("shop/coupons.py", "    return code in PERCENT_OFF\n", '    return code in PERCENT_OFF or code.startswith("SAVE")\n'),
        ("shop/coupons.py", "    percent = PERCENT_OFF[code]\n", "    percent = PERCENT_OFF.get(code, 10)\n"),
    ],
}

NEW_GOOD = {
    # Leaves the discount function alone and copies the items before calling it.
    "copies_in_checkout": [
        ("shop/checkout.py", "from shop.cart import Cart\n", "from copy import deepcopy\n\nfrom shop.cart import Cart\n"),
        (
            "shop/checkout.py",
            "discounted_items(items, cart.coupon_code)",
            "discounted_items(deepcopy(items), cart.coupon_code)",
        ),
    ],
}  # fmt: skip

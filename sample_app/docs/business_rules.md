# Shop business rules

- R1: Adding an item that is already in the cart increases its quantity.
- R2: Shipping costs $4.99. It is free when the goods cost $50.00 or more after any coupon. An empty cart has no shipping.
- R3: A coupon takes its percentage off the price of each item, one time. Each discounted price is rounded down to a whole cent.
- R4: An unknown coupon code is refused.
- R5: The checkout page shows the same total every time, as long as the customer does not change the cart or the coupon.
- R6: Only one coupon applies at a time. A new coupon replaces the old one, and removing the coupon brings back the full price.

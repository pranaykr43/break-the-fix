# Shop business rules

- R1: Pieces in a cart are held for that customer, so nobody else can take them. A request for more pieces than are left is refused, and a refused request holds nothing.
- R2: Adding an item that is already in the cart increases its quantity. Taking pieces out of a cart makes them available again.
- R3: From 10 pieces of one item, every piece of that item costs the bulk price. The checkout always uses today's prices.
- R4: A coupon takes a fixed amount off the goods, but never more than the goods cost. The discount is shared between the items by price, and the shares add up to exactly the discount.
- R5: A coupon works until the end of its last day. This is checked when it is added and again when the customer pays. Unknown and expired coupons are refused.
- R6: Shipping costs $4.99. It is free when the goods cost $50.00 or more after the coupon. An empty cart has no shipping.
- R7: A refund pays back what the customer paid for those pieces, after the coupon. When a price does not divide evenly, any piece may carry the extra cents, but refunding every piece pays back exactly what was paid. Nobody can refund more pieces than they bought. Shipping is not refunded, and refunded pieces are not sold again.
- R8: "Order again" starts a new cart with the same items and quantities. A finished order never changes, whatever happens to later carts.

from shop.cart import Cart
from shop.models import Order
from shop.prices import PriceList
from shop.stock import OutOfStock, Stock


def refund(order: Order, name: str, quantity: int = 1) -> int:
    """Send pieces back. Returns the cents the customer gets."""
    bought = next((line.quantity for line in order.lines if line.name == name), 0)
    already = order.refunded_pieces.get(name, 0)
    if quantity < 1 or already + quantity > bought:
        raise ValueError(f"Cannot refund {quantity} of {name}.")
    paid = order.paid_cents[name]
    amount = paid * (already + quantity) // bought - paid * already // bought
    order.refunded_pieces[name] = already + quantity
    return amount


def order_again(order: Order, stock: Stock, prices: PriceList) -> Cart:
    """Start a new cart with everything from an earlier order."""
    cart = Cart(stock, prices)
    try:
        for line in order.lines:
            cart.add(line.name, line.quantity)
    except OutOfStock:
        cart.empty()
        raise
    return cart


def receipt(order: Order) -> str:
    lines = [f"{line.quantity} x {line.name}: {order.paid_cents[line.name]}" for line in order.lines]
    return "\n".join([*lines, f"shipping: {order.shipping_cents}", f"total: {order.total_cents}"])

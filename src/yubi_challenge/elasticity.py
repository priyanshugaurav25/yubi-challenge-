from decimal import Decimal


def arc_price_elasticity(
    price_1: Decimal,
    quantity_1: Decimal,
    price_2: Decimal,
    quantity_2: Decimal,
) -> Decimal:
    """Signed midpoint (arc) price elasticity from two comparable observations."""
    values = (price_1, quantity_1, price_2, quantity_2)
    if not all(value.is_finite() for value in values):
        raise ValueError("prices and quantities must be finite")
    if price_1 <= 0 or price_2 <= 0:
        raise ValueError("prices must be positive")
    if quantity_1 < 0 or quantity_2 < 0:
        raise ValueError("quantities cannot be negative")
    average_price = (price_1 + price_2) / Decimal(2)
    average_quantity = (quantity_1 + quantity_2) / Decimal(2)
    if price_1 == price_2:
        raise ValueError("prices must differ to calculate price elasticity")
    if average_quantity == 0:
        raise ValueError("average quantity must be positive")
    pct_quantity = (quantity_2 - quantity_1) / average_quantity
    pct_price = (price_2 - price_1) / average_price
    return pct_quantity / pct_price

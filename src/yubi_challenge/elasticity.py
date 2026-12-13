from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Sequence


def _validate_pair(price_1: Decimal, quantity_1: Decimal, price_2: Decimal, quantity_2: Decimal) -> None:
    values = (price_1, quantity_1, price_2, quantity_2)
    if not all(isinstance(value, Decimal) and value.is_finite() for value in values):
        raise ValueError("prices and quantities must be finite Decimal values")
    if price_1 <= 0 or price_2 <= 0:
        raise ValueError("prices must be positive")
    if quantity_1 < 0 or quantity_2 < 0:
        raise ValueError("quantities cannot be negative")
    if price_1 == price_2:
        raise ValueError("prices must differ to calculate price elasticity")
    if (quantity_1 + quantity_2) == 0:
        raise ValueError("average quantity must be positive")


def arc_price_elasticity(
    price_1: Decimal,
    quantity_1: Decimal,
    price_2: Decimal,
    quantity_2: Decimal,
) -> Decimal:
    """Signed midpoint (arc) elasticity from two comparable observations."""
    _validate_pair(price_1, quantity_1, price_2, quantity_2)
    average_price = (price_1 + price_2) / Decimal(2)
    average_quantity = (quantity_1 + quantity_2) / Decimal(2)
    pct_quantity = (quantity_2 - quantity_1) / average_quantity
    pct_price = (price_2 - price_1) / average_price
    return pct_quantity / pct_price


def estimate_price_elasticity(observations: Sequence[tuple[Decimal, Decimal]]) -> dict[str, str | int | None]:
    """Estimate descriptive price elasticity from ordered (price, quantity) observations.

    Two observations use the midpoint arc formula. Three or more observations
    use OLS on ln(quantity) = intercept + beta * ln(price). The coefficient is
    descriptive association, not a causal demand estimate.
    """
    if len(observations) < 2:
        raise ValueError("at least two demand observations are required")
    prices = [row[0] for row in observations]
    quantities = [row[1] for row in observations]
    if not all(isinstance(v, Decimal) and v.is_finite() for v in prices + quantities):
        raise ValueError("prices and quantities must be finite Decimal values")
    if any(price <= 0 for price in prices):
        raise ValueError("prices must be positive")
    if any(quantity < 0 for quantity in quantities):
        raise ValueError("quantities cannot be negative")

    if len(observations) == 2:
        elasticity = arc_price_elasticity(prices[0], quantities[0], prices[1], quantities[1])
        return {
            "method": "MIDPOINT_ARC_ELASTICITY",
            "elasticity": str(elasticity),
            "r_squared": None,
            "sample_size": 2,
        }

    if any(quantity <= 0 for quantity in quantities):
        raise ValueError("log-log regression requires strictly positive quantities")
    with localcontext() as ctx:
        ctx.prec = 34
        xs = [price.ln() for price in prices]
        ys = [quantity.ln() for quantity in quantities]
        mean_x = sum(xs, Decimal(0)) / Decimal(len(xs))
        mean_y = sum(ys, Decimal(0)) / Decimal(len(ys))
        sxx = sum(((x - mean_x) ** 2 for x in xs), Decimal(0))
        syy = sum(((y - mean_y) ** 2 for y in ys), Decimal(0))
        sxy = sum(((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)), Decimal(0))
        if sxx == 0:
            raise ValueError("log prices must vary to estimate elasticity")
        beta = sxy / sxx
        intercept = mean_y - beta * mean_x
        residual_ss = sum(((y - (intercept + beta * x)) ** 2 for x, y in zip(xs, ys)), Decimal(0))
        if syy == 0:
            r_squared: Decimal | None = None  # Constant log-quantity: slope is estimable, R² is undefined.
        else:
            r_squared = Decimal(1) - residual_ss / syy
            # Guard harmless Decimal rounding excursions outside [0, 1].
            r_squared = min(Decimal(1), max(Decimal(0), r_squared))
        degrees_of_freedom = len(observations) - 2
        standard_error = (
            (residual_ss / Decimal(degrees_of_freedom) / sxx).sqrt()
            if degrees_of_freedom > 0 else None
        )
        return {
            "method": "OLS_LOG_LOG",
            "elasticity": str(beta),
            "intercept": str(intercept),
            "standard_error": str(standard_error) if standard_error is not None else None,
            "r_squared": str(r_squared) if r_squared is not None else None,
            "sample_size": len(observations),
        }

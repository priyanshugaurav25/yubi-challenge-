from __future__ import annotations

from bisect import bisect_left
from datetime import date
from decimal import Decimal, localcontext
from typing import Callable

from .conventions import year_fraction
from .models import ZeroCurve


def year_time(curve: ZeroCurve, maturity_date: date) -> Decimal:
    return year_fraction(curve.as_of, maturity_date, curve.day_count)


def _interpolated_rate(tenors: tuple[Decimal, ...], rates: tuple[Decimal, ...], tenor: Decimal) -> Decimal:
    if not tenor.is_finite() or tenor < 0:
        raise ValueError("tenor_years must be finite and non-negative")
    index = bisect_left(tenors, tenor)
    if index < len(tenors) and tenors[index] == tenor:
        return rates[index]
    if index == 0 or index == len(tenors):
        raise ValueError(
            f"Tenor {tenor} is outside curve range [{tenors[0]}, {tenors[-1]}]; extrapolation is disabled"
        )
    left_t, right_t = tenors[index - 1], tenors[index]
    left_r, right_r = rates[index - 1], rates[index]
    weight = (tenor - left_t) / (right_t - left_t)
    return left_r + weight * (right_r - left_r)


def zero_rate_at(curve: ZeroCurve, tenor_years: Decimal) -> Decimal:
    curve.validate()
    tenors = tuple(node.tenor_years for node in curve.nodes)
    rates = tuple(node.zero_rate for node in curve.nodes)
    return _interpolated_rate(tenors, rates, tenor_years)


def make_discount_factor_function(curve: ZeroCurve) -> Callable[[date], Decimal]:
    """Validate a curve once and return a cached date-to-discount-factor function.

    This avoids re-validating and linearly scanning every curve node for every
    coupon payment, especially when a batch shares one market snapshot.
    """
    curve.validate()
    tenors = tuple(node.tenor_years for node in curve.nodes)
    rates = tuple(node.zero_rate for node in curve.nodes)
    cache: dict[date, Decimal] = {}

    def calculate(maturity_date: date) -> Decimal:
        if maturity_date in cache:
            return cache[maturity_date]
        tenor = year_time(curve, maturity_date)
        if tenor < 0:
            raise ValueError("Cannot discount to a date before the curve as-of date")
        if tenor == 0:
            result = Decimal(1)
        else:
            rate = _interpolated_rate(tenors, rates, tenor)
            with localcontext() as ctx:
                ctx.prec = 34
                result = Decimal(1) / ((Decimal(1) + rate) ** tenor)
        cache[maturity_date] = result
        return result

    return calculate


def discount_factor(curve: ZeroCurve, maturity_date: date) -> Decimal:
    return make_discount_factor_function(curve)(maturity_date)

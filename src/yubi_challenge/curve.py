from __future__ import annotations

from bisect import bisect_left
from datetime import date
from decimal import Decimal, localcontext
from typing import Callable

from .conventions import year_fraction
from .models import ZeroCurve


def year_time(curve: ZeroCurve, maturity_date: date) -> Decimal:
    return year_fraction(curve.as_of, maturity_date, curve.day_count)


def _discount_from_rate(curve: ZeroCurve, rate: Decimal, tenor: Decimal) -> Decimal:
    if tenor == 0:
        return Decimal(1)
    if curve.compounding == "CONTINUOUS":
        return (-rate * tenor).exp()
    frequency = Decimal(curve.compounding_frequency)
    base = Decimal(1) + rate / frequency
    return base ** (-frequency * tenor)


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


def _interpolated_discount_factor(curve: ZeroCurve, tenor: Decimal) -> Decimal:
    tenors = tuple(node.tenor_years for node in curve.nodes)
    index = bisect_left(tenors, tenor)
    if index < len(tenors) and tenors[index] == tenor:
        return _discount_from_rate(curve, curve.nodes[index].zero_rate, tenor)
    if index == 0 or index == len(tenors):
        raise ValueError(
            f"Tenor {tenor} is outside curve range [{tenors[0]}, {tenors[-1]}]; extrapolation is disabled"
        )
    left = curve.nodes[index - 1]
    right = curve.nodes[index]
    left_df = _discount_from_rate(curve, left.zero_rate, left.tenor_years)
    right_df = _discount_from_rate(curve, right.zero_rate, right.tenor_years)
    weight = (tenor - left.tenor_years) / (right.tenor_years - left.tenor_years)
    result = left_df + weight * (right_df - left_df)
    if result <= 0 or not result.is_finite():
        raise ValueError("interpolated discount factor must be finite and positive")
    return result


def zero_rate_at(curve: ZeroCurve, tenor_years: Decimal) -> Decimal:
    curve.validate()
    if curve.interpolation != "LINEAR_ZERO_RATE":
        raise ValueError("zero_rate_at is only defined for LINEAR_ZERO_RATE interpolation")
    tenors = tuple(node.tenor_years for node in curve.nodes)
    rates = tuple(node.zero_rate for node in curve.nodes)
    return _interpolated_rate(tenors, rates, tenor_years)


def make_discount_factor_function(curve: ZeroCurve) -> Callable[[date], Decimal]:
    """Validate a curve once and return a cached date-to-discount-factor function."""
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
        with localcontext() as ctx:
            ctx.prec = 34
            if tenor == 0:
                result = Decimal(1)
            elif curve.interpolation == "LINEAR_ZERO_RATE":
                rate = _interpolated_rate(tenors, rates, tenor)
                result = _discount_from_rate(curve, rate, tenor)
            else:
                result = _interpolated_discount_factor(curve, tenor)
        if not result.is_finite() or result <= 0:
            raise ValueError("discount factor must be finite and positive")
        cache[maturity_date] = result
        return result

    return calculate


def discount_factor(curve: ZeroCurve, maturity_date: date) -> Decimal:
    return make_discount_factor_function(curve)(maturity_date)

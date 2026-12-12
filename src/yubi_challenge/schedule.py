from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

from .conventions import DayCount, add_months
from .models import BondTerms


@dataclass(frozen=True)
class CouponPeriod:
    accrual_start: date
    accrual_end: date
    payment_date: date
    reference_start: date
    reference_end: date


def generate_schedule(terms: BondTerms) -> list[CouponPeriod]:
    """Generate a maturity-anchored schedule, allowing a short first stub.

    Payment dates use the contractual coupon dates. For ACT/ACT ICMA, each
    period carries its notional regular reference period; this supports a short
    first stub, but not a long stub.
    """
    terms.validate()
    months = 12 // terms.coupon_frequency
    maturity_is_eom = terms.maturity_date.day == calendar.monthrange(
        terms.maturity_date.year, terms.maturity_date.month
    )[1]

    descending = [terms.maturity_date]
    k = 1
    while True:
        candidate = add_months(terms.maturity_date, -k * months, preserve_eom=maturity_is_eom)
        if candidate <= terms.issue_date:
            break
        descending.append(candidate)
        k += 1
        if k > 1200:
            raise ValueError("schedule generation exceeded safety limit")

    boundaries = [terms.issue_date] + list(reversed(descending[1:])) + [terms.maturity_date]
    clean_boundaries: list[date] = []
    for boundary in boundaries:
        if not clean_boundaries or clean_boundaries[-1] != boundary:
            clean_boundaries.append(boundary)

    periods: list[CouponPeriod] = []
    for start, end in zip(clean_boundaries, clean_boundaries[1:]):
        reference_end = end
        reference_start = add_months(end, -months, preserve_eom=maturity_is_eom)
        if terms.day_count == DayCount.ACT_ACT_ICMA:
            if start < reference_start:
                raise ValueError(
                    "Long ACT/ACT_ICMA first stub requires multiple quasi-coupon periods"
                )
            if start > reference_start and start != terms.issue_date:
                raise ValueError("Unsupported irregular ACT/ACT_ICMA coupon period")
        periods.append(CouponPeriod(start, end, end, reference_start, reference_end))
    return periods

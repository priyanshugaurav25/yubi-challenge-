from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

from .conventions import BusinessDayConvention, DayCount, add_months, adjust_business_day
from .models import BondTerms


@dataclass(frozen=True)
class CouponPeriod:
    accrual_start: date
    accrual_end: date
    payment_date: date
    reference_start: date
    reference_end: date
    reference_periods: tuple[tuple[date, date], ...]


def _schedule_boundaries(terms: BondTerms, months: int) -> tuple[list[date], date]:
    """Return accrual boundaries and the anchor for the notional coupon grid."""
    if terms.first_coupon_date is not None:
        anchor = terms.first_coupon_date
        boundaries = [terms.issue_date, anchor]
        cursor = anchor
        steps = 0
        preserve_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
        # Use the first coupon date as the schedule anchor; this handles a short
        # or long initial stub without shifting the stated first coupon date.
        while True:
            steps += 1
            if steps > 1200:
                raise ValueError("schedule generation exceeded safety limit")
            candidate = add_months(cursor, months, preserve_eom=preserve_eom)
            if candidate >= terms.maturity_date:
                break
            if terms.penultimate_coupon_date is not None and candidate >= terms.penultimate_coupon_date:
                break
            boundaries.append(candidate)
            cursor = candidate
        if terms.penultimate_coupon_date is not None:
            if terms.penultimate_coupon_date <= boundaries[-1]:
                raise ValueError("penultimate_coupon_date must follow generated coupon dates")
            boundaries.append(terms.penultimate_coupon_date)
        boundaries.append(terms.maturity_date)
        return boundaries, anchor

    if terms.penultimate_coupon_date is not None:
        anchor = terms.penultimate_coupon_date
        preserve_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
        descending = [anchor]
        cursor = anchor
        k = 1
        while True:
            candidate = add_months(anchor, -k * months, preserve_eom=preserve_eom)
            if candidate <= terms.issue_date:
                break
            descending.append(candidate)
            k += 1
            if k > 1200:
                raise ValueError("schedule generation exceeded safety limit")
        boundaries = [terms.issue_date] + list(reversed(descending)) + [terms.maturity_date]
        return boundaries, anchor

    anchor = terms.maturity_date
    preserve_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
    descending = [anchor]
    k = 1
    while True:
        candidate = add_months(anchor, -k * months, preserve_eom=preserve_eom)
        if candidate <= terms.issue_date:
            break
        descending.append(candidate)
        k += 1
        if k > 1200:
            raise ValueError("schedule generation exceeded safety limit")
    boundaries = [terms.issue_date] + list(reversed(descending[1:])) + [terms.maturity_date]
    return boundaries, anchor


def _reference_grid(
    start: date,
    end: date,
    anchor: date,
    months: int,
    preserve_eom: bool,
) -> tuple[tuple[date, date], ...]:
    """Build quasi-coupon reference periods that fully cover [start, end]."""
    left = anchor
    steps = 0
    while left > start:
        left = add_months(left, -months, preserve_eom=preserve_eom)
        steps += 1
        if steps > 1200:
            raise ValueError("reference-period generation exceeded safety limit")
    while True:
        next_date = add_months(left, months, preserve_eom=preserve_eom)
        if next_date > start:
            break
        left = next_date
    refs: list[tuple[date, date]] = []
    cursor = left
    while cursor < end:
        next_date = add_months(cursor, months, preserve_eom=preserve_eom)
        if next_date <= cursor:
            raise ValueError("invalid reference-period grid")
        refs.append((cursor, next_date))
        cursor = next_date
        if len(refs) > 1200:
            raise ValueError("reference-period generation exceeded safety limit")
    return tuple(refs)


def generate_schedule(terms: BondTerms) -> list[CouponPeriod]:
    """Generate contractual accrual periods and adjusted payment dates.

    Explicit first/penultimate coupon dates control stub placement. The coupon
    accrual boundaries are never moved by business-day adjustment; only the
    payment date is adjusted. This preserves the distinction between accrual
    and settlement conventions.
    """
    terms.validate()
    months = 12 // terms.coupon_frequency
    boundaries, anchor = _schedule_boundaries(terms, months)
    clean_boundaries: list[date] = []
    for boundary in boundaries:
        if not clean_boundaries or clean_boundaries[-1] != boundary:
            clean_boundaries.append(boundary)
    if len(clean_boundaries) < 2 or clean_boundaries[0] != terms.issue_date or clean_boundaries[-1] != terms.maturity_date:
        raise ValueError("generated coupon schedule does not cover issue date through maturity")

    anchor_is_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
    periods: list[CouponPeriod] = []
    previous_payment: date | None = None
    for index, (start, end) in enumerate(zip(clean_boundaries, clean_boundaries[1:])):
        refs = (
            _reference_grid(start, end, anchor, months, anchor_is_eom)
            if terms.day_count == DayCount.ACT_ACT_ICMA
            else ((start, end),)
        )
        convention = terms.business_day_convention
        if end == terms.maturity_date and terms.maturity_business_day_convention is not None:
            convention = terms.maturity_business_day_convention
        payment_date = adjust_business_day(end, convention, terms.holidays)
        if previous_payment is not None and payment_date <= previous_payment:
            raise ValueError("business-day adjustment produced non-increasing payment dates")
        previous_payment = payment_date
        periods.append(CouponPeriod(
            accrual_start=start,
            accrual_end=end,
            payment_date=payment_date,
            reference_start=refs[0][0],
            reference_end=refs[0][1],
            reference_periods=refs,
        ))
    return periods

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum
from typing import Iterable


class DayCount(str, Enum):
    """Day-count conventions supported by this reference implementation."""

    THIRTY_360 = "30/360"
    THIRTY_360_BOND_BASIS = "30/360_BOND_BASIS"
    THIRTY_360_US = "30/360_US"
    THIRTY_E_360 = "30E/360"
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT_ISDA"
    ACT_ACT_ICMA = "ACT/ACT_ICMA"


class BusinessDayConvention(str, Enum):
    """Payment-date adjustment rule; weekends and supplied holidays are non-business days."""

    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"
    MODIFIED_PRECEDING = "MODIFIED_PRECEDING"


def is_business_day(day: date, holidays: Iterable[date] = ()) -> bool:
    holiday_set = holidays if isinstance(holidays, (set, frozenset)) else set(holidays)
    return day.weekday() < 5 and day not in holiday_set


def adjust_business_day(
    day: date,
    convention: BusinessDayConvention,
    holidays: Iterable[date] = (),
) -> date:
    """Adjust a contractual date without changing its accrual-period boundary."""
    holiday_set = holidays if isinstance(holidays, (set, frozenset)) else set(holidays)
    def business(candidate: date) -> bool:
        return candidate.weekday() < 5 and candidate not in holiday_set

    if convention == BusinessDayConvention.UNADJUSTED or business(day):
        return day

    if convention in (BusinessDayConvention.FOLLOWING, BusinessDayConvention.MODIFIED_FOLLOWING):
        adjusted = day
        while not business(adjusted):
            adjusted += timedelta(days=1)
        if convention == BusinessDayConvention.MODIFIED_FOLLOWING and adjusted.month != day.month:
            adjusted = day
            while not business(adjusted):
                adjusted -= timedelta(days=1)
        return adjusted

    if convention in (BusinessDayConvention.PRECEDING, BusinessDayConvention.MODIFIED_PRECEDING):
        adjusted = day
        while not business(adjusted):
            adjusted -= timedelta(days=1)
        if convention == BusinessDayConvention.MODIFIED_PRECEDING and adjusted.month != day.month:
            adjusted = day
            while not business(adjusted):
                adjusted += timedelta(days=1)
        return adjusted

    raise ValueError(f"Unsupported business-day convention: {convention}")


def _actual_days(start: date, end: date) -> int:
    return (end - start).days


def _last_day_of_february(day: date) -> bool:
    return day.month == 2 and day.day == calendar.monthrange(day.year, 2)[1]


def _days_30_360(start: date, end: date, convention: DayCount) -> int:
    d1, d2 = start.day, end.day

    if convention == DayCount.THIRTY_360:
        # Simple 30-day-month convention used by the RBI G-Sec primer's description.
        d1, d2 = min(d1, 30), min(d2, 30)
    elif convention == DayCount.THIRTY_E_360:
        # European 30E/360: independently cap both day fields at 30.
        d1, d2 = min(d1, 30), min(d2, 30)
    elif convention == DayCount.THIRTY_360_BOND_BASIS:
        # 30/360 Bond Basis.
        if d1 == 31:
            d1 = 30
        if d2 == 31 and d1 == 30:
            d2 = 30
    elif convention == DayCount.THIRTY_360_US:
        # 30U/360 (NASD-style) February and month-end treatment.
        start_feb_eom = _last_day_of_february(start)
        end_feb_eom = _last_day_of_february(end)
        if start_feb_eom:
            d1 = 30
        if end_feb_eom and start_feb_eom:
            d2 = 30
        if d2 == 31 and d1 >= 30:
            d2 = 30
        if d1 == 31:
            d1 = 30
    else:
        raise ValueError(f"Not a 30/360 convention: {convention}")

    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def year_fraction(
    start: date,
    end: date,
    convention: DayCount,
    *,
    frequency: int = 1,
    reference_start: date | None = None,
    reference_end: date | None = None,
    reference_periods: tuple[tuple[date, date], ...] | None = None,
) -> Decimal:
    """Return the year fraction for [start, end] under an explicit convention.

    For ACT/ACT ICMA, reference_periods may contain one or more notional regular
    coupon periods. This supports short and long stubs when the schedule supplies
    a complete quasi-coupon grid.
    """
    if end < start:
        return -year_fraction(
            end, start, convention, frequency=frequency,
            reference_start=reference_start, reference_end=reference_end,
            reference_periods=reference_periods,
        )
    if end == start:
        return Decimal(0)

    days = _actual_days(start, end)
    if convention == DayCount.ACT_360:
        return Decimal(days) / Decimal(360)
    if convention == DayCount.ACT_365F:
        return Decimal(days) / Decimal(365)
    if convention in (
        DayCount.THIRTY_360,
        DayCount.THIRTY_360_BOND_BASIS,
        DayCount.THIRTY_360_US,
        DayCount.THIRTY_E_360,
    ):
        return Decimal(_days_30_360(start, end, convention)) / Decimal(360)
    if convention == DayCount.ACT_ACT_ISDA:
        total = Decimal(0)
        cursor = start
        while cursor < end:
            segment_end = min(end, date(cursor.year + 1, 1, 1))
            denominator = 366 if calendar.isleap(cursor.year) else 365
            total += Decimal((segment_end - cursor).days) / Decimal(denominator)
            cursor = segment_end
        return total
    if convention == DayCount.ACT_ACT_ICMA:
        if frequency not in (1, 2, 4, 12):
            raise ValueError("ACT/ACT_ICMA requires coupon frequency 1, 2, 4, or 12")
        refs = reference_periods
        if refs is None and reference_start is not None and reference_end is not None:
            refs = ((reference_start, reference_end),)
        if not refs:
            raise ValueError("ACT/ACT_ICMA requires reference coupon period(s)")
        total = Decimal(0)
        covered_days = 0
        for ref_start, ref_end in refs:
            if ref_end <= ref_start:
                raise ValueError("ACT/ACT_ICMA reference periods must have positive length")
            overlap_start = max(start, ref_start)
            overlap_end = min(end, ref_end)
            if overlap_end > overlap_start:
                overlap_days = (overlap_end - overlap_start).days
                reference_days = (ref_end - ref_start).days
                total += Decimal(overlap_days) / (Decimal(reference_days) * Decimal(frequency))
                covered_days += overlap_days
        if covered_days != days:
            raise ValueError("ACT/ACT_ICMA reference periods do not fully cover the accrual interval")
        return total

    raise ValueError(f"Unsupported day-count convention: {convention}")


def add_months(anchor: date, months: int, preserve_eom: bool = True) -> date:
    month_index = anchor.year * 12 + (anchor.month - 1) + months
    year, month0 = divmod(month_index, 12)
    month = month0 + 1
    last = calendar.monthrange(year, month)[1]
    anchor_is_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
    day = last if preserve_eom and anchor_is_eom else min(anchor.day, last)
    return date(year, month, day)

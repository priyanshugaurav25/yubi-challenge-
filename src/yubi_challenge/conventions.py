from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal
from enum import Enum


class DayCount(str, Enum):
    """Supported day-count conventions. Labels are explicit to avoid ambiguity."""

    THIRTY_360 = "30/360"                 # simple 30-day-month basis used in RBI G-Sec primer
    THIRTY_360_BOND_BASIS = "30/360_BOND_BASIS"  # 30/360 Bond Basis
    THIRTY_360_US = "30/360_US"           # 30U/360 / US (NASD-style)
    THIRTY_E_360 = "30E/360"              # European 30/360
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT_ISDA"
    ACT_ACT_ICMA = "ACT/ACT_ICMA"


def _actual_days(start: date, end: date) -> int:
    return (end - start).days


def _last_day_of_february(day: date) -> bool:
    return day.month == 2 and day.day == calendar.monthrange(day.year, 2)[1]


def _days_30_360(start: date, end: date, convention: DayCount) -> int:
    d1, d2 = start.day, end.day

    if convention in (DayCount.THIRTY_360, DayCount.THIRTY_E_360):
        # The RBI primer describes Indian G-Sec 30/360 as a 30-day month / 360-day
        # year calculation. This simple form caps both calendar-day fields at 30.
        # 30E/360 uses the same day-field caps for the supported non-ISDA variant.
        d1 = min(d1, 30)
        d2 = min(d2, 30)
    elif convention == DayCount.THIRTY_360_BOND_BASIS:
        if d1 == 31:
            d1 = 30
        if d2 == 31 and d1 == 30:
            d2 = 30
    elif convention == DayCount.THIRTY_360_US:
        # US/NASD 30U/360 February and month-end rules.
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
) -> Decimal:
    """Return the year fraction for [start, end] under an explicit convention.

    ACT/ACT ICMA uses the supplied notional reference coupon period. The
    interval must fit within that reference period; long stubs requiring
    multiple quasi-coupon periods are rejected instead of approximated.
    """
    if end < start:
        return -year_fraction(
            end, start, convention, frequency=frequency,
            reference_start=reference_start, reference_end=reference_end,
        )
    if end == start:
        return Decimal(0)

    days = _actual_days(start, end)
    if convention == DayCount.ACT_360:
        return Decimal(days) / Decimal(360)
    if convention == DayCount.ACT_365F:
        return Decimal(days) / Decimal(365)
    if convention in (DayCount.THIRTY_360, DayCount.THIRTY_360_BOND_BASIS, DayCount.THIRTY_360_US, DayCount.THIRTY_E_360):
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
        if reference_start is None or reference_end is None or reference_end <= reference_start:
            raise ValueError("ACT/ACT_ICMA requires a valid reference coupon period")
        if start < reference_start or end > reference_end:
            raise ValueError("ACT/ACT_ICMA interval must fit within the supplied reference coupon period")
        reference_days = (reference_end - reference_start).days
        return Decimal(days) / (Decimal(reference_days) * Decimal(frequency))

    raise ValueError(f"Unsupported day-count convention: {convention}")


def add_months(anchor: date, months: int, preserve_eom: bool = True) -> date:
    month_index = anchor.year * 12 + (anchor.month - 1) + months
    year, month0 = divmod(month_index, 12)
    month = month0 + 1
    last = calendar.monthrange(year, month)[1]
    anchor_is_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
    day = last if preserve_eom and anchor_is_eom else min(anchor.day, last)
    return date(year, month, day)

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from .conventions import BusinessDayConvention, DayCount

SUPPORTED_FREQUENCIES = (1, 2, 4, 12)


def _finite(value: Decimal, field: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{field} must be a finite decimal number")


def _plain_date(value: object, field: str) -> None:
    # datetime is a date subclass, but accepting it would silently discard its time.
    if not isinstance(value, date) or isinstance(value, datetime):
        raise ValueError(f"{field} must be a calendar date without a time component")


@dataclass(frozen=True)
class PrincipalRepayment:
    """Scheduled reduction of outstanding principal on a contractual coupon date."""

    date: date
    amount: Decimal


@dataclass(frozen=True)
class BondTerms:
    instrument_id: str
    currency: str
    face_value: Decimal
    coupon_rate: Decimal
    coupon_frequency: int
    issue_date: date
    maturity_date: date
    settlement_date: date
    day_count: DayCount
    business_day_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    maturity_business_day_convention: BusinessDayConvention | None = None
    holiday_calendar_id: str = "WEEKENDS_ONLY"
    holidays: tuple[date, ...] = ()
    first_coupon_date: date | None = None
    penultimate_coupon_date: date | None = None
    principal_repayments: tuple[PrincipalRepayment, ...] = ()
    redemption_price_per_100: Decimal = Decimal("100")

    def validate(self) -> None:
        if not isinstance(self.instrument_id, str) or not self.instrument_id.strip():
            raise ValueError("instrument_id is required")
        if (
            not isinstance(self.currency, str) or len(self.currency.strip()) != 3
            or not self.currency.isascii() or not self.currency.isalpha()
        ):
            raise ValueError("currency must be a three-letter ASCII alphabetic code, e.g. INR")
        _finite(self.face_value, "face_value")
        _finite(self.coupon_rate, "coupon_rate")
        _finite(self.redemption_price_per_100, "redemption_price_per_100")
        if self.face_value <= 0:
            raise ValueError("face_value must be positive")
        if self.coupon_rate < 0:
            raise ValueError("coupon_rate cannot be negative")
        if self.redemption_price_per_100 <= 0:
            raise ValueError("redemption_price_per_100 must be positive")
        if isinstance(self.coupon_frequency, bool) or not isinstance(self.coupon_frequency, int):
            raise ValueError("coupon_frequency must be an integer")
        if self.coupon_frequency not in SUPPORTED_FREQUENCIES:
            raise ValueError(f"coupon_frequency must be one of {SUPPORTED_FREQUENCIES}")
        if not isinstance(self.day_count, DayCount):
            raise ValueError("day_count must be a supported DayCount value")
        if not isinstance(self.business_day_convention, BusinessDayConvention):
            raise ValueError("business_day_convention must be a supported BusinessDayConvention")
        if self.maturity_business_day_convention is not None and not isinstance(self.maturity_business_day_convention, BusinessDayConvention):
            raise ValueError("maturity_business_day_convention must be a supported BusinessDayConvention")
        _plain_date(self.issue_date, "issue_date")
        _plain_date(self.maturity_date, "maturity_date")
        _plain_date(self.settlement_date, "settlement_date")
        if self.first_coupon_date is not None:
            _plain_date(self.first_coupon_date, "first_coupon_date")
        if self.penultimate_coupon_date is not None:
            _plain_date(self.penultimate_coupon_date, "penultimate_coupon_date")
        if not self.issue_date < self.maturity_date:
            raise ValueError("issue_date must be before maturity_date")
        if not self.issue_date <= self.settlement_date < self.maturity_date:
            raise ValueError("settlement_date must be on/after issue and before maturity")
        if self.first_coupon_date is not None and not self.issue_date < self.first_coupon_date < self.maturity_date:
            raise ValueError("first_coupon_date must be strictly between issue_date and maturity_date")
        if self.penultimate_coupon_date is not None and not self.issue_date < self.penultimate_coupon_date < self.maturity_date:
            raise ValueError("penultimate_coupon_date must be strictly between issue_date and maturity_date")
        if (
            self.first_coupon_date is not None
            and self.penultimate_coupon_date is not None
            and self.penultimate_coupon_date <= self.first_coupon_date
        ):
            raise ValueError("penultimate_coupon_date must be after first_coupon_date")
        if not isinstance(self.holiday_calendar_id, str) or not self.holiday_calendar_id.strip():
            raise ValueError("holiday_calendar_id is required")
        if not isinstance(self.holidays, tuple):
            raise ValueError("holidays must be an immutable tuple of dates")
        for index, holiday in enumerate(self.holidays):
            _plain_date(holiday, f"holidays[{index}]")
        if len(self.holidays) != len(set(self.holidays)):
            raise ValueError("holidays must not contain duplicates")
        if not isinstance(self.principal_repayments, tuple):
            raise ValueError("principal_repayments must be a tuple of PrincipalRepayment values")
        previous_date: date | None = None
        total_repayment = Decimal(0)
        for index, repayment in enumerate(self.principal_repayments):
            if not isinstance(repayment, PrincipalRepayment):
                raise ValueError("principal_repayments must contain PrincipalRepayment values")
            _plain_date(repayment.date, f"principal_repayments[{index}].date")
            _finite(repayment.amount, f"principal_repayments[{index}].amount")
            if repayment.amount <= 0:
                raise ValueError("principal repayment amounts must be positive")
            if not self.issue_date < repayment.date <= self.maturity_date:
                raise ValueError("principal repayment dates must be after issue and no later than maturity")
            if previous_date is not None and repayment.date <= previous_date:
                raise ValueError("principal repayment dates must be strictly increasing")
            previous_date = repayment.date
            total_repayment += repayment.amount
        if self.principal_repayments:
            if self.principal_repayments[-1].date != self.maturity_date:
                raise ValueError("principal repayment schedule must repay the final principal at maturity")
            if total_repayment != self.face_value:
                raise ValueError("principal repayments must sum exactly to face_value")


@dataclass(frozen=True)
class CurveNode:
    tenor_years: Decimal
    zero_rate: Decimal


@dataclass(frozen=True)
class ZeroCurve:
    curve_id: str
    currency: str
    as_of: date
    nodes: tuple[CurveNode, ...]
    compounding: str = "ANNUAL"
    day_count: DayCount = DayCount.ACT_365F
    interpolation: str = "LINEAR_ZERO_RATE"
    compounding_frequency: int = 1
    source: str = "UNSPECIFIED"
    source_timestamp: str | None = None

    def validate(self) -> None:
        if not isinstance(self.curve_id, str) or not self.curve_id.strip():
            raise ValueError("curve_id is required")
        if (
            not isinstance(self.currency, str) or len(self.currency.strip()) != 3
            or not self.currency.isascii() or not self.currency.isalpha()
        ):
            raise ValueError("curve currency must be a three-letter ASCII alphabetic code")
        _plain_date(self.as_of, "curve as_of")
        if not self.nodes:
            raise ValueError("curve must contain at least one node")
        if not isinstance(self.compounding, str):
            raise ValueError("compounding must be a string")
        if isinstance(self.compounding_frequency, bool) or not isinstance(self.compounding_frequency, int):
            raise ValueError("compounding_frequency must be an integer")
        if not isinstance(self.day_count, DayCount):
            raise ValueError("curve day_count must be a supported DayCount value")
        if not isinstance(self.interpolation, str):
            raise ValueError("interpolation must be a string")
        if not isinstance(self.nodes, tuple) or any(not isinstance(node, CurveNode) for node in self.nodes):
            raise ValueError("nodes must be an immutable tuple of CurveNode values")
        if self.compounding not in {"ANNUAL", "PERIODIC", "CONTINUOUS"}:
            raise ValueError("compounding must be ANNUAL, PERIODIC or CONTINUOUS")
        if self.compounding == "ANNUAL" and self.compounding_frequency != 1:
            raise ValueError("ANNUAL compounding requires compounding_frequency=1")
        if self.compounding == "CONTINUOUS" and self.compounding_frequency != 1:
            raise ValueError("CONTINUOUS compounding requires compounding_frequency=1")
        if isinstance(self.compounding_frequency, bool) or self.compounding_frequency not in (1, 2, 4, 12):
            raise ValueError("compounding_frequency must be 1, 2, 4 or 12")
        if self.day_count == DayCount.ACT_ACT_ICMA:
            raise ValueError("ACT/ACT_ICMA is a coupon-period convention and is not a curve time basis")
        if self.interpolation not in {"LINEAR_ZERO_RATE", "LINEAR_DISCOUNT_FACTOR"}:
            raise ValueError("interpolation must be LINEAR_ZERO_RATE or LINEAR_DISCOUNT_FACTOR")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("curve source is required")
        if self.source_timestamp is not None:
            from datetime import datetime
            if not isinstance(self.source_timestamp, str):
                raise ValueError("source_timestamp must be an ISO-8601 timestamp")
            try:
                timestamp = datetime.fromisoformat(self.source_timestamp)
            except ValueError as exc:
                raise ValueError("source_timestamp must be an ISO-8601 timestamp") from exc
            if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                raise ValueError("source_timestamp must include a timezone offset")
        previous = Decimal("-Infinity")
        rate_floor = Decimal(-self.compounding_frequency) if self.compounding != "CONTINUOUS" else Decimal("-Infinity")
        for index, node in enumerate(self.nodes):
            _finite(node.tenor_years, f"nodes[{index}].tenor_years")
            _finite(node.zero_rate, f"nodes[{index}].zero_rate")
            if node.tenor_years <= 0:
                raise ValueError("curve tenors must be positive")
            if node.tenor_years <= previous:
                raise ValueError("curve tenors must be strictly increasing")
            if self.compounding != "CONTINUOUS" and node.zero_rate <= rate_floor:
                raise ValueError("zero rate is outside the supported compounding domain")
            previous = node.tenor_years

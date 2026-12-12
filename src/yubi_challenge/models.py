from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .conventions import DayCount


SUPPORTED_FREQUENCIES = (1, 2, 4, 12)


def _finite(value: Decimal, field: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{field} must be a finite decimal number")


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

    def validate(self) -> None:
        if not self.instrument_id or not self.instrument_id.strip():
            raise ValueError("instrument_id is required")
        if not self.currency or len(self.currency.strip()) != 3 or not self.currency.isalpha():
            raise ValueError("currency must be a three-letter alphabetic code, e.g. INR")
        _finite(self.face_value, "face_value")
        _finite(self.coupon_rate, "coupon_rate")
        if self.face_value <= 0:
            raise ValueError("face_value must be positive")
        if self.coupon_rate < 0:
            raise ValueError("coupon_rate cannot be negative")
        if isinstance(self.coupon_frequency, bool) or not isinstance(self.coupon_frequency, int):
            raise ValueError("coupon_frequency must be an integer")
        if self.coupon_frequency not in SUPPORTED_FREQUENCIES:
            raise ValueError(f"coupon_frequency must be one of {SUPPORTED_FREQUENCIES}")
        if not self.issue_date < self.maturity_date:
            raise ValueError("issue_date must be before maturity_date")
        if not self.issue_date <= self.settlement_date < self.maturity_date:
            raise ValueError("settlement_date must be on/after issue and before maturity")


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

    def validate(self) -> None:
        if not self.curve_id or not self.curve_id.strip():
            raise ValueError("curve_id is required")
        if not self.currency or len(self.currency.strip()) != 3 or not self.currency.isalpha():
            raise ValueError("curve currency must be a three-letter alphabetic code")
        if not self.nodes:
            raise ValueError("curve must contain at least one node")
        if self.compounding != "ANNUAL":
            raise ValueError("This implementation supports ANNUAL compounding only")
        if self.day_count == DayCount.ACT_ACT_ICMA:
            raise ValueError("ACT/ACT_ICMA is a coupon-period convention and is not supported as a curve time basis")
        previous = Decimal("-Infinity")
        for index, node in enumerate(self.nodes):
            _finite(node.tenor_years, f"nodes[{index}].tenor_years")
            _finite(node.zero_rate, f"nodes[{index}].zero_rate")
            if node.tenor_years <= 0:
                raise ValueError("curve tenors must be positive")
            if node.tenor_years <= previous:
                raise ValueError("curve tenors must be strictly increasing")
            if node.zero_rate <= Decimal("-1"):
                raise ValueError("annual-compounded zero rates must be greater than -100%")
            previous = node.tenor_years

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext

from .conventions import year_fraction
from .curve import make_discount_factor_function
from .models import BondTerms, ZeroCurve
from .schedule import CouponPeriod, generate_schedule


@dataclass(frozen=True)
class CashFlowResult:
    accrual_start: str
    accrual_end: str
    payment_date: str
    coupon_amount: str
    principal_amount: str
    total_amount: str
    year_fraction: str
    discount_factor: str
    present_value: str


@dataclass(frozen=True)
class PricingResult:
    instrument_id: str
    currency: str
    face_value: str
    coupon_rate: str
    coupon_frequency: int
    day_count: str
    valuation_date: str
    settlement_date: str
    market_snapshot_id: str
    curve_compounding: str
    curve_day_count: str
    price_basis: str
    dirty_price: str
    accrued_interest: str
    clean_price: str
    accrued_interest_per_100: str
    dirty_price_per_100: str
    clean_price_per_100: str
    cash_flows: tuple[CashFlowResult, ...]


def _fmt(value: Decimal, places: str = "0.000000") -> str:
    return str(value.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def _period_year_fraction(terms: BondTerms, period: CouponPeriod, start=None, end=None) -> Decimal:
    return year_fraction(
        start or period.accrual_start,
        end or period.accrual_end,
        terms.day_count,
        frequency=terms.coupon_frequency,
        reference_start=period.reference_start,
        reference_end=period.reference_end,
    )


def _coupon_amount(terms: BondTerms, period: CouponPeriod) -> tuple[Decimal, Decimal]:
    yf = _period_year_fraction(terms, period)
    return terms.face_value * terms.coupon_rate * yf, yf


def accrued_interest(terms: BondTerms, periods: list[CouponPeriod]) -> Decimal:
    """Accrued coupon interest at settlement, on the instrument's face amount."""
    settle = terms.settlement_date
    for period in periods:
        if period.accrual_start <= settle < period.accrual_end:
            yf = _period_year_fraction(terms, period, period.accrual_start, settle)
            return terms.face_value * terms.coupon_rate * yf
    if any(settle == p.accrual_start or settle == p.accrual_end for p in periods):
        return Decimal(0)
    raise ValueError("Settlement date is not covered by the generated coupon schedule")


def _validate_pair(terms: BondTerms, curve: ZeroCurve) -> None:
    terms.validate()
    if terms.currency.upper() != curve.currency.upper():
        raise ValueError("Bond currency and curve currency do not match")
    if curve.as_of != terms.settlement_date:
        raise ValueError(
            "For this reference implementation, curve.as_of must equal settlement_date "
            "so the market snapshot and pricing date are explicit"
        )


def _price_bond_with_discount_function(terms: BondTerms, curve: ZeroCurve, df_for_date) -> PricingResult:
    periods = generate_schedule(terms)
    results: list[CashFlowResult] = []

    with localcontext() as ctx:
        ctx.prec = 34
        ai = accrued_interest(terms, periods)
        dirty = Decimal(0)
        for period in periods:
            if period.payment_date <= terms.settlement_date:
                continue
            coupon, period_yf = _coupon_amount(terms, period)
            principal = Decimal(0)
            if period.accrual_end == terms.maturity_date:
                principal = terms.face_value
            total = coupon + principal
            df = df_for_date(period.payment_date)
            pv = total * df
            dirty += pv
            results.append(CashFlowResult(
                accrual_start=period.accrual_start.isoformat(),
                accrual_end=period.accrual_end.isoformat(),
                payment_date=period.payment_date.isoformat(),
                coupon_amount=_fmt(coupon),
                principal_amount=_fmt(principal),
                total_amount=_fmt(total),
                year_fraction=_fmt(period_yf, "0.000000000000"),
                discount_factor=_fmt(df, "0.000000000000"),
                present_value=_fmt(pv, "0.000000"),
            ))

        clean = dirty - ai
        per_100_factor = Decimal(100) / terms.face_value
        return PricingResult(
            instrument_id=terms.instrument_id,
            currency=terms.currency.upper(),
            face_value=_fmt(terms.face_value, "0.000000"),
            coupon_rate=_fmt(terms.coupon_rate, "0.0000000000"),
            coupon_frequency=terms.coupon_frequency,
            day_count=terms.day_count.value,
            valuation_date=curve.as_of.isoformat(),
            settlement_date=terms.settlement_date.isoformat(),
            market_snapshot_id=curve.curve_id,
            curve_compounding=curve.compounding,
            curve_day_count=curve.day_count.value,
            price_basis="PER_100_FACE",
            dirty_price=_fmt(dirty, "0.00000000"),
            accrued_interest=_fmt(ai, "0.00000000"),
            clean_price=_fmt(clean, "0.00000000"),
            accrued_interest_per_100=_fmt(ai * per_100_factor, "0.000000"),
            dirty_price_per_100=_fmt(dirty * per_100_factor, "0.000000"),
            clean_price_per_100=_fmt(clean * per_100_factor, "0.000000"),
            cash_flows=tuple(results),
        )


def price_bond(terms: BondTerms, curve: ZeroCurve) -> PricingResult:
    """Price a fixed-rate bullet bond from a supplied annual-compounded zero curve."""
    df_for_date = make_discount_factor_function(curve)  # validates curve once
    _validate_pair(terms, curve)
    return _price_bond_with_discount_function(terms, curve, df_for_date)


def price_bonds(terms: list[BondTerms], curve: ZeroCurve) -> list[PricingResult]:
    """Price a batch against one immutable market snapshot with shared DF cache."""
    if not terms:
        raise ValueError("at least one bond is required")
    ids = [bond.instrument_id for bond in terms]
    if len(ids) != len(set(ids)):
        raise ValueError("batch contains duplicate instrument_id values")
    df_for_date = make_discount_factor_function(curve)  # validates once and shares cache
    for bond in terms:
        _validate_pair(bond, curve)
    return [_price_bond_with_discount_function(bond, curve, df_for_date) for bond in terms]

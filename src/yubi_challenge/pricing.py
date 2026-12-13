from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext

from .conventions import year_fraction
from .curve import make_discount_factor_function
from .models import BondTerms, PrincipalRepayment, ZeroCurve
from .schedule import CouponPeriod, generate_schedule


@dataclass(frozen=True)
class CashFlowResult:
    accrual_start: str
    accrual_end: str
    payment_date: str
    opening_principal: str
    coupon_amount: str
    principal_reduction: str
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
    business_day_convention: str
    maturity_business_day_convention: str
    holiday_calendar_id: str
    valuation_date: str
    settlement_date: str
    market_snapshot_id: str
    market_data_source: str
    market_data_source_timestamp: str | None
    curve_compounding: str
    curve_compounding_frequency: int
    curve_day_count: str
    curve_interpolation: str
    redemption_price_per_100: str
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
        reference_periods=period.reference_periods,
    )


def _repayment_map(terms: BondTerms, periods: list[CouponPeriod]) -> dict:
    if not terms.principal_repayments:
        return {terms.maturity_date: terms.face_value}
    allowed_dates = {period.accrual_end for period in periods}
    repayments = {item.date: item.amount for item in terms.principal_repayments}
    unsupported = sorted(set(repayments) - allowed_dates)
    if unsupported:
        raise ValueError(
            "principal repayment dates must coincide with contractual coupon dates: "
            + ", ".join(day.isoformat() for day in unsupported)
        )
    return repayments


def accrued_interest(terms: BondTerms, periods: list[CouponPeriod]) -> Decimal:
    """Accrued interest on outstanding principal at settlement, in currency units."""
    with localcontext() as ctx:
        ctx.prec = 34
        settle = terms.settlement_date
        repayment_map = _repayment_map(terms, periods)
        outstanding = terms.face_value
        for period in periods:
            if period.accrual_start <= settle < period.accrual_end:
                yf = _period_year_fraction(terms, period, period.accrual_start, settle)
                return outstanding * terms.coupon_rate * yf
            outstanding -= repayment_map.get(period.accrual_end, Decimal(0))
            if outstanding < 0:
                raise ValueError("principal repayment exceeds outstanding principal")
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


def _price_bond_with_discount_function(
    terms: BondTerms,
    curve: ZeroCurve,
    df_for_date,
    periods: list[CouponPeriod] | None = None,
) -> PricingResult:
    periods = periods if periods is not None else generate_schedule(terms)
    repayment_map = _repayment_map(terms, periods)
    for period in periods:
        lower, upper = sorted((period.accrual_end, period.payment_date))
        if lower <= terms.settlement_date < upper:
            raise ValueError(
                "settlement falls between contractual accrual end and adjusted payment date; "
                "coupon entitlement/ex-coupon handling is not implemented"
            )
    if periods[-1].payment_date <= terms.settlement_date:
        raise ValueError("settlement must precede the adjusted maturity payment date")
    results: list[CashFlowResult] = []

    with localcontext() as ctx:
        ctx.prec = 34
        ai = accrued_interest(terms, periods)
        dirty = Decimal(0)
        outstanding = terms.face_value
        for period in periods:
            period_yf = _period_year_fraction(terms, period)
            coupon = outstanding * terms.coupon_rate * period_yf
            principal_reduction = repayment_map.get(period.accrual_end, Decimal(0))
            if principal_reduction > outstanding:
                raise ValueError("principal repayment exceeds outstanding principal")
            principal_amount = principal_reduction
            if period.accrual_end == terms.maturity_date:
                principal_amount = principal_reduction * terms.redemption_price_per_100 / Decimal(100)
            total = coupon + principal_amount

            if period.payment_date > terms.settlement_date:
                df = df_for_date(period.payment_date)
                pv = total * df
                dirty += pv
                results.append(CashFlowResult(
                    accrual_start=period.accrual_start.isoformat(),
                    accrual_end=period.accrual_end.isoformat(),
                    payment_date=period.payment_date.isoformat(),
                    opening_principal=_fmt(outstanding),
                    coupon_amount=_fmt(coupon),
                    principal_reduction=_fmt(principal_reduction),
                    principal_amount=_fmt(principal_amount),
                    total_amount=_fmt(total),
                    year_fraction=_fmt(period_yf, "0.000000000000"),
                    discount_factor=_fmt(df, "0.000000000000"),
                    present_value=_fmt(pv, "0.000000"),
                ))
            outstanding -= principal_reduction
        if outstanding != 0:
            raise ValueError("principal repayment schedule does not amortize outstanding principal to zero")

        clean = dirty - ai
        per_100_factor = Decimal(100) / terms.face_value
        maturity_bdc = terms.maturity_business_day_convention or terms.business_day_convention
        return PricingResult(
            instrument_id=terms.instrument_id,
            currency=terms.currency.upper(),
            face_value=_fmt(terms.face_value, "0.000000"),
            coupon_rate=_fmt(terms.coupon_rate, "0.0000000000"),
            coupon_frequency=terms.coupon_frequency,
            day_count=terms.day_count.value,
            business_day_convention=terms.business_day_convention.value,
            maturity_business_day_convention=maturity_bdc.value,
            holiday_calendar_id=terms.holiday_calendar_id,
            valuation_date=curve.as_of.isoformat(),
            settlement_date=terms.settlement_date.isoformat(),
            market_snapshot_id=curve.curve_id,
            market_data_source=curve.source,
            market_data_source_timestamp=curve.source_timestamp,
            curve_compounding=curve.compounding,
            curve_compounding_frequency=curve.compounding_frequency,
            curve_day_count=curve.day_count.value,
            curve_interpolation=curve.interpolation,
            redemption_price_per_100=_fmt(terms.redemption_price_per_100),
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
    """Price a fixed-rate bond (bullet or scheduled amortization) from a zero curve."""
    _validate_pair(terms, curve)
    df_for_date = make_discount_factor_function(curve)  # validates curve once
    return _price_bond_with_discount_function(terms, curve, df_for_date)


def price_bonds(terms: list[BondTerms], curve: ZeroCurve) -> list[PricingResult]:
    """Price a batch against one immutable market snapshot with a shared DF cache."""
    if not terms:
        raise ValueError("at least one bond is required")
    ids = [bond.instrument_id for bond in terms]
    if len(ids) != len(set(ids)):
        raise ValueError("batch contains duplicate instrument_id values")
    df_for_date = make_discount_factor_function(curve)  # validates once for the shared batch snapshot
    schedule_cache: dict[tuple, list[CouponPeriod]] = {}
    results: list[PricingResult] = []
    for bond in terms:
        _validate_pair(bond, curve)
        schedule_key = (
            bond.issue_date, bond.maturity_date, bond.coupon_frequency, bond.day_count,
            bond.business_day_convention, bond.maturity_business_day_convention,
            bond.holidays, bond.first_coupon_date, bond.penultimate_coupon_date,
        )
        periods = schedule_cache.get(schedule_key)
        if periods is None:
            periods = generate_schedule(bond)
            schedule_cache[schedule_key] = periods
        results.append(_price_bond_with_discount_function(bond, curve, df_for_date, periods))
    return results

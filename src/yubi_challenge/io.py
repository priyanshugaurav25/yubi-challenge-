from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .conventions import BusinessDayConvention, DayCount
from .models import BondTerms, CurveNode, PrincipalRepayment, ZeroCurve


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON numeric constant is not allowed: {value}")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON object key is not allowed: {key}")
        result[key] = value
    return result


def _read_json(path: str | Path) -> Any:
    try:
        return json.loads(
            Path(path).read_text(encoding="utf-8"),
            parse_float=Decimal,
            parse_constant=_reject_constant,
            object_pairs_hook=_reject_duplicate_keys,
        )
    except OSError as exc:
        raise ValueError(f"Cannot read input file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc


def _decimal(raw: Any, field: str) -> Decimal:
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field} must be a decimal number") from exc
    if not value.is_finite():
        raise ValueError(f"{field} must be finite")
    return value


def _date(raw: Any, field: str) -> date:
    if not isinstance(raw, str):
        raise ValueError(f"{field} must be an ISO-8601 date string")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 date string") from exc


def _parse_frequency(raw: Any, field: str = "coupon_frequency") -> int:
    if isinstance(raw, bool):
        raise ValueError(f"{field} must be an integer")
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if not value.is_finite() or value != value.to_integral_value():
        raise ValueError(f"{field} must be an integer")
    return int(value)


def load_bond_data(raw: dict[str, Any]) -> BondTerms:
    if not isinstance(raw, dict):
        raise ValueError("each bond input must be a JSON object")
    required = {
        "instrument_id", "currency", "face_value", "coupon_rate", "coupon_frequency",
        "issue_date", "maturity_date", "settlement_date", "day_count",
    }
    optional = {
        "business_day_convention", "maturity_business_day_convention", "holiday_calendar_id",
        "holidays", "first_coupon_date", "penultimate_coupon_date", "principal_repayments",
        "redemption_price_per_100",
    }
    missing = sorted(required - raw.keys())
    if missing:
        raise ValueError(f"Bond input is missing required fields: {', '.join(missing)}")
    unsupported = sorted(raw.keys() - required - optional)
    if unsupported:
        raise ValueError(f"Bond input contains unsupported fields: {', '.join(unsupported)}")
    holidays_raw = raw.get("holidays", [])
    repayments_raw = raw.get("principal_repayments", [])
    if not isinstance(raw["instrument_id"], str) or not raw["instrument_id"].strip():
        raise ValueError("instrument_id must be a non-empty string")
    if not isinstance(raw["currency"], str):
        raise ValueError("currency must be a three-letter string")
    if not isinstance(raw.get("holiday_calendar_id", "WEEKENDS_ONLY"), str):
        raise ValueError("holiday_calendar_id must be a string")
    if not isinstance(holidays_raw, list):
        raise ValueError("holidays must be an array of ISO-8601 date strings")
    if not isinstance(repayments_raw, list):
        raise ValueError("principal_repayments must be an array")
    for index, item in enumerate(repayments_raw):
        if not isinstance(item, dict) or set(item) != {"date", "amount"}:
            raise ValueError(f"principal_repayments[{index}] must contain exactly date and amount")
    try:
        repayments = tuple(
            PrincipalRepayment(
                date=_date(item["date"], f"principal_repayments[{index}].date"),
                amount=_decimal(item["amount"], f"principal_repayments[{index}].amount"),
            )
            for index, item in enumerate(repayments_raw)
        )
        bond = BondTerms(
            instrument_id=raw["instrument_id"],
            currency=raw["currency"].upper(),
            face_value=_decimal(raw["face_value"], "face_value"),
            coupon_rate=_decimal(raw["coupon_rate"], "coupon_rate"),
            coupon_frequency=_parse_frequency(raw["coupon_frequency"]),
            issue_date=_date(raw["issue_date"], "issue_date"),
            maturity_date=_date(raw["maturity_date"], "maturity_date"),
            settlement_date=_date(raw["settlement_date"], "settlement_date"),
            day_count=DayCount(raw["day_count"]),
            business_day_convention=BusinessDayConvention(raw.get("business_day_convention", "UNADJUSTED")),
            maturity_business_day_convention=(
                BusinessDayConvention(raw["maturity_business_day_convention"])
                if raw.get("maturity_business_day_convention") is not None else None
            ),
            holiday_calendar_id=raw.get("holiday_calendar_id", "WEEKENDS_ONLY"),
            holidays=tuple(_date(item, "holidays[]") for item in holidays_raw),
            first_coupon_date=(
                _date(raw["first_coupon_date"], "first_coupon_date")
                if raw.get("first_coupon_date") is not None else None
            ),
            penultimate_coupon_date=(
                _date(raw["penultimate_coupon_date"], "penultimate_coupon_date")
                if raw.get("penultimate_coupon_date") is not None else None
            ),
            principal_repayments=repayments,
            redemption_price_per_100=_decimal(raw.get("redemption_price_per_100", "100"), "redemption_price_per_100"),
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise ValueError(f"Invalid bond terms: {exc}") from exc
    bond.validate()
    return bond


def load_bond(path: str | Path) -> BondTerms:
    raw = _read_json(path)
    if not isinstance(raw, dict):
        raise ValueError("Bond JSON must contain an object")
    return load_bond_data(raw)


def load_bonds(path: str | Path) -> list[BondTerms]:
    raw = _read_json(path)
    if not isinstance(raw, list) or not raw:
        raise ValueError("Batch bond JSON must contain a non-empty array of bond objects")
    bonds = [load_bond_data(item) for item in raw]
    ids = [bond.instrument_id for bond in bonds]
    if len(ids) != len(set(ids)):
        raise ValueError("Batch input contains duplicate instrument_id values")
    return bonds


def load_curve_data(raw: dict[str, Any]) -> ZeroCurve:
    if not isinstance(raw, dict):
        raise ValueError("curve input must be a JSON object")
    required = {"curve_id", "currency", "as_of", "nodes"}
    optional = {
        "compounding", "compounding_frequency", "day_count", "interpolation", "source", "source_timestamp"
    }
    missing = sorted(required - raw.keys())
    if missing:
        raise ValueError(f"Curve input is missing required fields: {', '.join(missing)}")
    unsupported = sorted(raw.keys() - required - optional)
    if unsupported:
        raise ValueError(f"Curve input contains unsupported fields: {', '.join(unsupported)}")
    if not isinstance(raw["nodes"], list):
        raise ValueError("curve nodes must be an array")
    if not isinstance(raw["curve_id"], str) or not raw["curve_id"].strip():
        raise ValueError("curve_id must be a non-empty string")
    if not isinstance(raw["currency"], str):
        raise ValueError("curve currency must be a three-letter string")
    if not isinstance(raw.get("source", "UNSPECIFIED"), str):
        raise ValueError("curve source must be a string")
    try:
        nodes_list: list[CurveNode] = []
        for index, node in enumerate(raw["nodes"]):
            if not isinstance(node, dict) or set(node) != {"tenor_years", "zero_rate"}:
                raise ValueError(f"nodes[{index}] must contain exactly tenor_years and zero_rate")
            nodes_list.append(CurveNode(
                _decimal(node["tenor_years"], f"nodes[{index}].tenor_years"),
                _decimal(node["zero_rate"], f"nodes[{index}].zero_rate"),
            ))
        frequency = _parse_frequency(raw.get("compounding_frequency", 1), "compounding_frequency")
        curve = ZeroCurve(
            curve_id=raw["curve_id"],
            currency=raw["currency"].upper(),
            as_of=_date(raw["as_of"], "as_of"),
            nodes=tuple(nodes_list),
            compounding=str(raw.get("compounding", "ANNUAL")).upper(),
            day_count=DayCount(raw.get("day_count", "ACT/365F")),
            interpolation=str(raw.get("interpolation", "LINEAR_ZERO_RATE")).upper(),
            compounding_frequency=frequency,
            source=raw.get("source", "UNSPECIFIED"),
            source_timestamp=raw.get("source_timestamp"),
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise ValueError(f"Invalid zero curve: {exc}") from exc
    curve.validate()
    return curve


def load_curve(path: str | Path) -> ZeroCurve:
    raw = _read_json(path)
    if not isinstance(raw, dict):
        raise ValueError("Curve JSON must contain an object")
    return load_curve_data(raw)

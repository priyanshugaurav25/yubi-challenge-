from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .conventions import DayCount
from .models import BondTerms, CurveNode, ZeroCurve


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON numeric constant is not allowed: {value}")


def _read_json(path: str | Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), parse_float=Decimal, parse_constant=_reject_constant)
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


def _parse_frequency(raw: Any) -> int:
    if isinstance(raw, bool):
        raise ValueError("coupon_frequency must be an integer")
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError("coupon_frequency must be an integer") from exc
    if not value.is_finite() or value != value.to_integral_value():
        raise ValueError("coupon_frequency must be an integer")
    return int(value)


def load_bond_data(raw: dict[str, Any]) -> BondTerms:
    if not isinstance(raw, dict):
        raise ValueError("each bond input must be a JSON object")
    required = {
        "instrument_id", "currency", "face_value", "coupon_rate", "coupon_frequency",
        "issue_date", "maturity_date", "settlement_date", "day_count",
    }
    missing = sorted(required - raw.keys())
    if missing:
        raise ValueError(f"Bond input is missing required fields: {', '.join(missing)}")
    unsupported = sorted(raw.keys() - required)
    if unsupported:
        raise ValueError(f"Bond input contains unsupported fields: {', '.join(unsupported)}")
    try:
        bond = BondTerms(
            instrument_id=str(raw["instrument_id"]),
            currency=str(raw["currency"]).upper(),
            face_value=_decimal(raw["face_value"], "face_value"),
            coupon_rate=_decimal(raw["coupon_rate"], "coupon_rate"),
            coupon_frequency=_parse_frequency(raw["coupon_frequency"]),
            issue_date=date.fromisoformat(raw["issue_date"]),
            maturity_date=date.fromisoformat(raw["maturity_date"]),
            settlement_date=date.fromisoformat(raw["settlement_date"]),
            day_count=DayCount(raw["day_count"]),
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
    missing = sorted(required - raw.keys())
    if missing:
        raise ValueError(f"Curve input is missing required fields: {', '.join(missing)}")
    if not isinstance(raw["nodes"], list):
        raise ValueError("curve nodes must be an array")
    try:
        nodes = tuple(
            CurveNode(_decimal(node["tenor_years"], "tenor_years"), _decimal(node["zero_rate"], "zero_rate"))
            for node in raw["nodes"]
        )
        curve = ZeroCurve(
            curve_id=str(raw["curve_id"]),
            currency=str(raw["currency"]).upper(),
            as_of=date.fromisoformat(raw["as_of"]),
            nodes=nodes,
            compounding=str(raw.get("compounding", "ANNUAL")).upper(),
            day_count=DayCount(raw.get("day_count", "ACT/365F")),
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

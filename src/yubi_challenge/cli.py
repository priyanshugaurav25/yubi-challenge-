from __future__ import annotations

import argparse
import csv
import json
import os
import tempfile
from dataclasses import asdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .elasticity import estimate_price_elasticity
from .io import load_bond, load_bonds, load_curve
from .pricing import price_bond, price_bonds


def _load_demand_csv(path: str | Path, expected_instrument_id: str) -> dict:
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        required = {"instrument_id", "observation_date", "price_per_100"}
        if reader.fieldnames and len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("demand CSV must not contain duplicate column names")
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError(f"demand CSV must contain columns: {', '.join(sorted(required))}")
        quantity_column = "quantity_demanded" if "quantity_demanded" in reader.fieldnames else "quantity"
        if quantity_column not in reader.fieldnames:
            raise ValueError("demand CSV must contain quantity_demanded (preferred) or quantity")
        rows = list(reader)
    if any(None in row for row in rows):
        raise ValueError("demand CSV contains more fields than its header")
    if len(rows) < 2:
        raise ValueError("demand CSV must contain at least two comparable observations")
    if any(row["instrument_id"] != expected_instrument_id for row in rows):
        raise ValueError("demand observations must match the priced instrument_id")
    try:
        dates = [date.fromisoformat(row["observation_date"]) for row in rows]
        prices = [Decimal(row["price_per_100"]) for row in rows]
        quantities = [Decimal(row[quantity_column]) for row in rows]
    except (TypeError, ValueError, InvalidOperation) as exc:
        raise ValueError(f"invalid demand observation: {exc}") from exc
    if any(not value.is_finite() for value in prices + quantities):
        raise ValueError("demand prices and quantities must be finite")
    if dates != sorted(dates) or len(dates) != len(set(dates)):
        raise ValueError("demand observations must have unique, increasing observation_date values")
    estimate = estimate_price_elasticity(list(zip(prices, quantities)))
    return {
        **estimate,
        "instrument_id": expected_instrument_id,
        "observation_start": dates[0].isoformat(),
        "observation_end": dates[-1].isoformat(),
        "price_unit": "PER_100_FACE",
        "quantity_field": quantity_column,
        "interpretation_note": (
            "Descriptive price-quantity association only; quantity must represent demand or a stated proxy. "
            "This estimate is not causal and is not applied as a multiplier to bond fair value."
        ),
    }


def _atomic_write_json(path: str | Path, payload: object) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(temporary, destination)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministic fixed-rate bond pricing from a supplied zero curve")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--bond", help="One bond term-sheet JSON")
    mode.add_argument("--batch-json", help="JSON array of bond term sheets, priced against one curve snapshot")
    parser.add_argument("--curve", required=True, help="Normalized zero-curve JSON")
    parser.add_argument("--output", default="pricing_result.json", help="Output JSON path")
    parser.add_argument("--demand-csv", help="Optional comparable price/quantity observations CSV; only valid with --bond")
    args = parser.parse_args()

    try:
        curve = load_curve(args.curve)
        if args.bond:
            bond = load_bond(args.bond)
            result = price_bond(bond, curve)
            payload = asdict(result)
            if args.demand_csv:
                payload["price_elasticity"] = _load_demand_csv(args.demand_csv, bond.instrument_id)
            summary = {
                "instrument_id": result.instrument_id,
                "currency": result.currency,
                "clean_price_per_100": result.clean_price_per_100,
                "dirty_price_per_100": result.dirty_price_per_100,
                "accrued_interest": result.accrued_interest,
            }
        else:
            if args.demand_csv:
                raise ValueError("--demand-csv is only supported with --bond, not --batch-json")
            bonds = load_bonds(args.batch_json)
            results = price_bonds(bonds, curve)
            payload = {
                "market_snapshot_id": curve.curve_id,
                "instrument_count": len(results),
                "results": [asdict(result) for result in results],
            }
            summary = {
                "market_snapshot_id": curve.curve_id,
                "instrument_count": len(results),
                "output": args.output,
            }
        _atomic_write_json(args.output, payload)
        summary["output"] = args.output
        print(json.dumps(summary, indent=2))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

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

from .elasticity import arc_price_elasticity
from .io import load_bond, load_bonds, load_curve
from .pricing import price_bond, price_bonds


def _load_demand_csv(path: str | Path, expected_instrument_id: str) -> dict:
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        required = {"instrument_id", "observation_date", "price_per_100", "quantity"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError(f"demand CSV must contain columns: {', '.join(sorted(required))}")
        rows = list(reader)
    if len(rows) != 2:
        raise ValueError("demand CSV must contain exactly two comparable observations")
    if any(row["instrument_id"] != expected_instrument_id for row in rows):
        raise ValueError("demand observations must match the priced instrument_id")
    try:
        dates = [date.fromisoformat(row["observation_date"]) for row in rows]
        prices = [Decimal(row["price_per_100"]) for row in rows]
        quantities = [Decimal(row["quantity"]) for row in rows]
    except (TypeError, ValueError, InvalidOperation) as exc:
        raise ValueError(f"invalid demand observation: {exc}") from exc
    if dates[1] <= dates[0]:
        raise ValueError("demand observations must be ordered by increasing observation_date")
    elasticity = arc_price_elasticity(prices[0], quantities[0], prices[1], quantities[1])
    return {
        "method": "MIDPOINT_ARC_ELASTICITY",
        "instrument_id": expected_instrument_id,
        "observation_1_date": dates[0].isoformat(),
        "observation_2_date": dates[1].isoformat(),
        "price_1_per_100": str(prices[0]),
        "quantity_1": str(quantities[0]),
        "price_2_per_100": str(prices[1]),
        "quantity_2": str(quantities[1]),
        "elasticity": str(elasticity),
        "interpretation_note": "Separate descriptive demand analysis; not applied as a multiplier to bond fair value.",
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
    parser.add_argument("--demand-csv", help="Optional two-observation CSV; only valid with --bond")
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

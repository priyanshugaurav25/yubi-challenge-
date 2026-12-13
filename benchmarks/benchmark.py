from __future__ import annotations

import math
import os
import platform
import statistics
import sys
import time
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from yubi_challenge.conventions import DayCount
from yubi_challenge.io import load_bond, load_curve
from yubi_challenge.models import CurveNode, ZeroCurve
from yubi_challenge.pricing import price_bond, price_bonds


def nearest_rank_percentile(values: list[float], percentile: float) -> float:
    """Nearest-rank percentile, reported in the unit actually measured (batch ms)."""
    ordered = sorted(values)
    rank = max(1, math.ceil((percentile / 100) * len(ordered)))
    return ordered[rank - 1]


def run_case(name: str, bonds, curve, repetitions: int) -> None:
    price = price_bond if len(bonds) == 1 else price_bonds
    for _ in range(5):
        price(bonds[0], curve) if len(bonds) == 1 else price(bonds, curve)

    batch_timings_ms: list[float] = []
    total_instruments = len(bonds) * repetitions
    start_all = time.perf_counter()
    for _ in range(repetitions):
        start = time.perf_counter()
        price(bonds[0], curve) if len(bonds) == 1 else price(bonds, curve)
        batch_timings_ms.append((time.perf_counter() - start) * 1000)
    elapsed = time.perf_counter() - start_all

    mean_batch = statistics.mean(batch_timings_ms)
    print(f"case={name}")
    print(f"instruments_per_batch={len(bonds)}")
    print(f"cashflows_per_instrument={len(price_bond(bonds[0], curve).cash_flows)}")
    print(f"repetitions={repetitions}")
    print(f"total_instruments={total_instruments}")
    print(f"total_seconds={elapsed:.6f}")
    print(f"throughput_instruments_per_second={total_instruments / elapsed:.2f}")
    print(f"mean_batch_latency_ms={mean_batch:.4f}")
    print(f"p50_batch_latency_ms={nearest_rank_percentile(batch_timings_ms, 50):.4f}")
    print(f"p95_batch_latency_ms={nearest_rank_percentile(batch_timings_ms, 95):.4f}")
    print(f"mean_latency_normalized_per_instrument_ms={mean_batch / len(bonds):.6f}")
    print()


def main() -> None:
    sample_bond = load_bond(ROOT / "sample" / "bond.json")
    sample_curve = load_curve(ROOT / "sample" / "curve.json")
    sample_batch = [replace(sample_bond, instrument_id=f"{sample_bond.instrument_id}_{i:04d}") for i in range(100)]

    start_date = date(2026, 12, 10)
    long_bond = replace(
        sample_bond,
        instrument_id="BENCHMARK_30Y",
        issue_date=start_date,
        maturity_date=date(2056, 12, 10),
        settlement_date=start_date,
        first_coupon_date=None,
        penultimate_coupon_date=None,
        principal_repayments=(),
        coupon_rate=Decimal("0.07"),
        day_count=DayCount.THIRTY_360,
        business_day_convention=sample_bond.business_day_convention,
        maturity_business_day_convention=sample_bond.maturity_business_day_convention,
    )
    long_nodes = tuple(
        CurveNode(Decimal(i) / Decimal(4), Decimal("0.0600") + Decimal(i) * Decimal("0.00005"))
        for i in range(1, 122)
    )
    long_curve = ZeroCurve(
        "SYNTHETIC_30Y_ZERO", "INR", start_date, long_nodes,
        "ANNUAL", DayCount.ACT_365F,
        source="SYNTHETIC_BENCHMARK",
    )
    long_batch = [replace(long_bond, instrument_id=f"BENCHMARK_30Y_{i:04d}") for i in range(100)]

    print(f"python={sys.version.split()[0]}")
    print(f"platform={platform.platform()}")
    print(f"machine={platform.machine()}")
    print(f"processor={platform.processor() or 'not reported'}")
    print(f"logical_cpus={os.cpu_count()}")
    print("warmup_batches=5")
    print("note=local in-memory microbenchmarks; batch p50/p95 are batch latencies, not per-instrument distributions")
    print()
    run_case("single_sample_instrument", [sample_bond], sample_curve, repetitions=2000)
    run_case("batch_100_sample_instruments", sample_batch, sample_curve, repetitions=100)
    run_case("batch_100_30y_instruments_synthetic_curve", long_batch, long_curve, repetitions=30)


if __name__ == "__main__":
    main()

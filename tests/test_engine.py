from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from yubi_challenge.conventions import DayCount, year_fraction
from yubi_challenge.curve import discount_factor, zero_rate_at
from yubi_challenge.elasticity import arc_price_elasticity
from yubi_challenge.io import load_bond, load_bonds, load_curve
from yubi_challenge.models import CurveNode, ZeroCurve
from yubi_challenge.pricing import accrued_interest, price_bond, price_bonds
from yubi_challenge.schedule import generate_schedule


class DayCountTests(unittest.TestCase):
    def test_act_360(self):
        self.assertEqual(year_fraction(date(2026, 1, 1), date(2026, 4, 1), DayCount.ACT_360), Decimal(90) / Decimal(360))

    def test_act_365f(self):
        self.assertEqual(year_fraction(date(2026, 1, 1), date(2026, 4, 1), DayCount.ACT_365F), Decimal(90) / Decimal(365))

    def test_30_360_half_year(self):
        self.assertEqual(year_fraction(date(2026, 1, 1), date(2026, 7, 1), DayCount.THIRTY_360), Decimal("0.5"))

    def test_30e_360_caps_day_31(self):
        got = year_fraction(date(2026, 1, 31), date(2026, 3, 31), DayCount.THIRTY_E_360)
        self.assertEqual(got, Decimal(60) / Decimal(360))

    def test_rbi_30_360_caps_both_day_fields(self):
        got = year_fraction(date(2026, 1, 29), date(2026, 3, 31), DayCount.THIRTY_360)
        self.assertEqual(got, Decimal(61) / Decimal(360))

    def test_bond_basis_and_european_differ_when_end_day_31_and_start_day_29(self):
        start, end = date(2026, 1, 29), date(2026, 3, 31)
        bond_basis = year_fraction(start, end, DayCount.THIRTY_360_BOND_BASIS)
        european = year_fraction(start, end, DayCount.THIRTY_E_360)
        self.assertEqual(bond_basis, Decimal(62) / Decimal(360))
        self.assertEqual(european, Decimal(61) / Decimal(360))

    def test_30_360_us_february_eom_rule(self):
        got = year_fraction(date(2024, 2, 29), date(2024, 8, 31), DayCount.THIRTY_360_US)
        self.assertEqual(got, Decimal("0.5"))

    def test_act_act_isda_crosses_leap_year(self):
        got = year_fraction(date(2023, 12, 1), date(2024, 2, 1), DayCount.ACT_ACT_ISDA)
        expected = Decimal(31) / Decimal(365) + Decimal(31) / Decimal(366)
        self.assertEqual(got, expected)

    def test_act_act_isda_full_leap_year(self):
        got = year_fraction(date(2024, 1, 1), date(2025, 1, 1), DayCount.ACT_ACT_ISDA)
        self.assertEqual(got, Decimal(1))

    def test_act_act_icma_regular_period(self):
        start, end = date(2026, 1, 1), date(2026, 7, 1)
        got = year_fraction(start, end, DayCount.ACT_ACT_ICMA, frequency=2,
                            reference_start=start, reference_end=end)
        self.assertEqual(got, Decimal("0.5"))

    def test_act_act_icma_short_first_stub(self):
        got = year_fraction(date(2026, 2, 1), date(2026, 7, 1), DayCount.ACT_ACT_ICMA,
                            frequency=2, reference_start=date(2026, 1, 1), reference_end=date(2026, 7, 1))
        expected = Decimal(150) / (Decimal(181) * Decimal(2))
        self.assertEqual(got, expected)

    def test_negative_interval_is_signed(self):
        forward = year_fraction(date(2026, 1, 1), date(2026, 4, 1), DayCount.ACT_365F)
        reverse = year_fraction(date(2026, 4, 1), date(2026, 1, 1), DayCount.ACT_365F)
        self.assertEqual(reverse, -forward)


class ScheduleTests(unittest.TestCase):
    def test_semiannual_schedule(self):
        bond = load_bond(ROOT / "sample" / "bond.json")
        schedule = generate_schedule(bond)
        self.assertEqual(schedule[0].accrual_start, date(2024, 1, 1))
        self.assertEqual(schedule[-1].accrual_end, date(2029, 1, 1))
        self.assertEqual(len(schedule), 10)

    def test_schedule_preserves_maturity_end_of_month_anchor(self):
        bond = load_bond(ROOT / "sample" / "bond.json")
        eom_bond = replace(
            bond, issue_date=date(2024, 2, 29), maturity_date=date(2026, 2, 28),
            settlement_date=date(2024, 2, 29),
        )
        schedule = generate_schedule(eom_bond)
        self.assertEqual(
            [period.accrual_end for period in schedule],
            [date(2024, 8, 31), date(2025, 2, 28), date(2025, 8, 31), date(2026, 2, 28)],
        )

    def test_short_first_stub_icma_is_supported(self):
        bond = load_bond(ROOT / "sample" / "bond.json")
        stub = replace(bond, issue_date=date(2024, 2, 1), day_count=DayCount.ACT_ACT_ICMA)
        schedule = generate_schedule(stub)
        self.assertEqual(schedule[0].reference_start, date(2024, 1, 1))
        self.assertEqual(schedule[0].reference_end, date(2024, 7, 1))
        self.assertEqual(schedule[0].accrual_start, date(2024, 2, 1))

class CurveTests(unittest.TestCase):
    def setUp(self):
        self.curve = ZeroCurve("C", "INR", date(2026, 1, 1), (
            CurveNode(Decimal("1"), Decimal("0.05")),
            CurveNode(Decimal("3"), Decimal("0.07")),
        ))

    def test_linear_interpolation(self):
        self.assertEqual(zero_rate_at(self.curve, Decimal("2")), Decimal("0.06"))

    def test_exact_curve_node_rate(self):
        self.assertEqual(zero_rate_at(self.curve, Decimal("3")), Decimal("0.07"))

    def test_no_extrapolation(self):
        with self.assertRaises(ValueError):
            zero_rate_at(self.curve, Decimal("4"))

    def test_discount_factor_at_curve_as_of_is_one(self):
        self.assertEqual(discount_factor(self.curve, self.curve.as_of), Decimal(1))

    def test_discount_factor_below_one_for_positive_rate(self):
        got = discount_factor(self.curve, date(2027, 1, 1))
        self.assertLess(got, Decimal(1))
        self.assertGreater(got, Decimal(0))

    def test_negative_rate_can_produce_discount_factor_above_one(self):
        curve = ZeroCurve("NEG", "INR", date(2026, 1, 1), (
            CurveNode(Decimal("1"), Decimal("-0.01")),
            CurveNode(Decimal("2"), Decimal("-0.01")),
        ))
        self.assertGreater(discount_factor(curve, date(2027, 1, 1)), Decimal(1))

    def test_unsorted_curve_rejected(self):
        curve = ZeroCurve("BAD", "INR", date(2026, 1, 1), (
            CurveNode(Decimal("2"), Decimal("0.05")),
            CurveNode(Decimal("1"), Decimal("0.06")),
        ))
        with self.assertRaises(ValueError):
            curve.validate()

    def test_act_act_icma_rejected_as_curve_time_basis(self):
        curve = replace(self.curve, day_count=DayCount.ACT_ACT_ICMA)
        with self.assertRaises(ValueError):
            curve.validate()

    def test_non_finite_curve_rejected(self):
        curve = ZeroCurve("BAD", "INR", date(2026, 1, 1), (
            CurveNode(Decimal("1"), Decimal("NaN")),
        ))
        with self.assertRaises(ValueError):
            curve.validate()


class PricingTests(unittest.TestCase):
    def setUp(self):
        self.bond = load_bond(ROOT / "sample" / "bond.json")
        self.curve = load_curve(ROOT / "sample" / "curve.json")

    def test_sample_pricing_runs_and_reconciles(self):
        result = price_bond(self.bond, self.curve)
        self.assertGreater(Decimal(result.dirty_price), Decimal(0))
        self.assertEqual(Decimal(result.dirty_price) - Decimal(result.accrued_interest), Decimal(result.clean_price))
        pv_total = sum((Decimal(cf.present_value) for cf in result.cash_flows), Decimal(0))
        self.assertAlmostEqual(float(pv_total - Decimal(result.dirty_price)), 0.0, places=4)
        self.assertEqual(Decimal(result.accrued_interest_per_100),
                         (Decimal(result.accrued_interest) * Decimal(100) / self.bond.face_value).quantize(Decimal("0.000001")))
        self.assertEqual(len(result.cash_flows), 5)

    def test_currency_mismatch_rejected(self):
        curve = replace(self.curve, currency="USD")
        with self.assertRaises(ValueError):
            price_bond(self.bond, curve)

    def test_curve_date_mismatch_rejected(self):
        curve = replace(self.curve, as_of=date(2026, 12, 9))
        with self.assertRaises(ValueError):
            price_bond(self.bond, curve)

    def test_higher_zero_curve_reduces_bond_price(self):
        higher = replace(self.curve, curve_id="HIGHER", nodes=tuple(
            CurveNode(n.tenor_years, n.zero_rate + Decimal("0.01")) for n in self.curve.nodes
        ))
        self.assertLess(Decimal(price_bond(self.bond, higher).dirty_price),
                        Decimal(price_bond(self.bond, self.curve).dirty_price))

    def test_coupon_cash_flow_matches_face_rate_and_half_year_fraction(self):
        first = price_bond(self.bond, self.curve).cash_flows[0]
        self.assertEqual((first.accrual_start, first.accrual_end), ("2026-07-01", "2027-01-01"))
        self.assertEqual(Decimal(first.year_fraction), Decimal("0.5"))
        expected_coupon = self.bond.face_value * self.bond.coupon_rate * Decimal("0.5")
        self.assertEqual(Decimal(first.coupon_amount), expected_coupon.quantize(Decimal("0.000001")))

    def test_accrued_interest_uses_bond_day_count(self):
        periods = generate_schedule(self.bond)
        self.assertEqual(accrued_interest(self.bond, periods), Decimal("3166.750000"))

    def test_settlement_on_coupon_date_has_zero_accrual(self):
        bond = replace(self.bond, settlement_date=date(2027, 1, 1))
        periods = generate_schedule(bond)
        self.assertEqual(accrued_interest(bond, periods), Decimal(0))
        self.assertTrue(periods)

    def test_cash_flow_on_settlement_date_is_excluded(self):
        settlement = date(2026, 7, 1)
        bond = replace(self.bond, settlement_date=settlement)
        curve = replace(self.curve, as_of=settlement)
        result = price_bond(bond, curve)
        self.assertEqual(result.cash_flows[0].payment_date, "2027-01-01")
        self.assertTrue(all(cf.payment_date > settlement.isoformat() for cf in result.cash_flows))

    def test_zero_coupon_bond_has_no_coupon_cash_flows(self):
        bond = replace(self.bond, coupon_rate=Decimal(0))
        result = price_bond(bond, self.curve)
        self.assertEqual(Decimal(result.accrued_interest), Decimal(0))
        self.assertTrue(all(Decimal(cf.coupon_amount) == 0 for cf in result.cash_flows))
        self.assertGreater(Decimal(result.dirty_price), Decimal(0))

    def test_maturity_principal_equals_face_value(self):
        result = price_bond(self.bond, self.curve)
        self.assertEqual(Decimal(result.cash_flows[-1].principal_amount), self.bond.face_value)

    def test_batch_pricing_is_deterministic(self):
        second = replace(self.bond, instrument_id="SAMPLE_2", coupon_rate=Decimal("0.08"))
        batch = price_bonds([self.bond, second], self.curve)
        self.assertEqual(len(batch), 2)
        self.assertEqual(batch[0], price_bond(self.bond, self.curve))

    def test_batch_duplicate_ids_rejected(self):
        with self.assertRaises(ValueError):
            price_bonds([self.bond, self.bond], self.curve)

    def test_long_maturity_pricing_with_synthetic_curve(self):
        start = date(2026, 12, 10)
        bond = replace(
            self.bond, instrument_id="LONG_30Y", issue_date=start,
            maturity_date=date(2056, 12, 10), settlement_date=start,
            day_count=DayCount.THIRTY_360,
        )
        nodes = tuple(
            CurveNode(Decimal(i) / Decimal(4), Decimal("0.06"))
            for i in range(1, 122)
        )
        curve = ZeroCurve("LONG_CURVE", "INR", start, nodes, "ANNUAL", DayCount.ACT_365F)
        result = price_bond(bond, curve)
        self.assertEqual(len(result.cash_flows), 60)
        self.assertGreater(Decimal(result.dirty_price), Decimal(0))

    def test_icma_short_first_stub_pricing(self):
        bond = replace(self.bond, issue_date=date(2024, 2, 1), day_count=DayCount.ACT_ACT_ICMA)
        result = price_bond(bond, self.curve)
        self.assertGreater(Decimal(result.dirty_price), Decimal(0))


class ElasticityTests(unittest.TestCase):
    def test_midpoint_elasticity(self):
        got = arc_price_elasticity(Decimal("100"), Decimal("1000"), Decimal("110"), Decimal("900"))
        expected = (Decimal(-100) / Decimal(950)) / (Decimal(10) / Decimal(105))
        self.assertEqual(got, expected)
        self.assertLess(got, Decimal(0))

    def test_equal_prices_rejected(self):
        with self.assertRaises(ValueError):
            arc_price_elasticity(Decimal("100"), Decimal("1000"), Decimal("100"), Decimal("900"))

    def test_zero_quantities_rejected(self):
        with self.assertRaisesRegex(ValueError, "average quantity must be positive"):
            arc_price_elasticity(Decimal("100"), Decimal(0), Decimal("110"), Decimal(0))

    def test_non_finite_observation_rejected(self):
        with self.assertRaises(ValueError):
            arc_price_elasticity(Decimal("100"), Decimal("NaN"), Decimal("110"), Decimal("900"))


class InputAndCliTests(unittest.TestCase):
    def test_batch_loader_and_cli(self):
        bond_json = json.loads((ROOT / "sample" / "bond.json").read_text())
        second = dict(bond_json)
        second["instrument_id"] = "12"
        with tempfile.TemporaryDirectory() as temp:
            batch_path = Path(temp) / "bonds.json"
            output_path = Path(temp) / "result.json"
            batch_path.write_text(json.dumps([bond_json, second]))
            bonds = load_bonds(batch_path)
            self.assertEqual(len(bonds), 2)
            subprocess.run([
                sys.executable, "-m", "yubi_challenge.cli",
                "--batch-json", str(batch_path), "--curve", str(ROOT / "sample" / "curve.json"),
                "--output", str(output_path),
            ], cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
               check=True, capture_output=True, text=True)
            payload = json.loads(output_path.read_text())
            self.assertEqual(payload["instrument_count"], 2)

    def test_non_integral_coupon_frequency_rejected(self):
        raw = json.loads((ROOT / "sample" / "bond.json").read_text())
        raw["coupon_frequency"] = 2.5
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad_bond.json"
            path.write_text(json.dumps(raw))
            with self.assertRaises(ValueError):
                load_bond(path)

    def test_missing_required_bond_field_rejected(self):
        raw = json.loads((ROOT / "sample" / "bond.json").read_text())
        del raw["maturity_date"]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "missing_maturity.json"
            path.write_text(json.dumps(raw))
            with self.assertRaisesRegex(ValueError, "maturity_date"):
                load_bond(path)

    def test_unsupported_bond_parameter_rejected(self):
        raw = json.loads((ROOT / "sample" / "bond.json").read_text())
        raw["unexpected_parameter"] = "value"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "extra_bond_field.json"
            path.write_text(json.dumps(raw))
            with self.assertRaisesRegex(ValueError, "unsupported fields"):
                load_bond(path)

    def test_non_finite_json_number_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad_curve.json"
            path.write_text('{"curve_id":"C","currency":"INR","as_of":"2026-12-10","nodes":[{"tenor_years":1,"zero_rate":NaN}]}')
            with self.assertRaises(ValueError):
                load_curve(path)

    def test_cli_rejects_demand_csv_for_batch(self):
        with tempfile.TemporaryDirectory() as temp:
            batch_path = Path(temp) / "bonds.json"
            batch_path.write_text(json.dumps([json.loads((ROOT / "sample" / "bond.json").read_text())]))
            proc = subprocess.run([
                sys.executable, "-m", "yubi_challenge.cli", "--batch-json", str(batch_path),
                "--curve", str(ROOT / "sample" / "curve.json"), "--demand-csv", str(ROOT / "sample" / "demand.csv"),
                "--output", str(Path(temp) / "out.json"),
            ], cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
               capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("only supported with --bond", proc.stderr)

    def test_single_cli_includes_elasticity_result(self):
        with tempfile.TemporaryDirectory() as temp:
            output_path = Path(temp) / "single_result.json"
            subprocess.run([
                sys.executable, "-m", "yubi_challenge.cli",
                "--bond", str(ROOT / "sample" / "bond.json"),
                "--curve", str(ROOT / "sample" / "curve.json"),
                "--demand-csv", str(ROOT / "sample" / "demand.csv"),
                "--output", str(output_path),
            ], cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
               check=True, capture_output=True, text=True)
            payload = json.loads(output_path.read_text())
            self.assertEqual(payload["price_elasticity"]["method"], "MIDPOINT_ARC_ELASTICITY")
            self.assertEqual(payload["price_elasticity"]["instrument_id"], "1")

    def test_cli_rejects_demand_observations_out_of_order(self):
        demand = (
            "instrument_id,observation_date,price_per_100,quantity\n"
            "1,2026-12-10,101.00,980\n"
            "1,2026-12-09,100.00,1000\n"
        )
        with tempfile.TemporaryDirectory() as temp:
            demand_path = Path(temp) / "out_of_order.csv"
            output_path = Path(temp) / "result.json"
            demand_path.write_text(demand)
            proc = subprocess.run([
                sys.executable, "-m", "yubi_challenge.cli",
                "--bond", str(ROOT / "sample" / "bond.json"),
                "--curve", str(ROOT / "sample" / "curve.json"),
                "--demand-csv", str(demand_path),
                "--output", str(output_path),
            ], cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
               capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("ordered by increasing observation_date", proc.stderr)


if __name__ == "__main__":
    unittest.main()

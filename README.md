# Yubi Assignment 1 — High-Precision Bond Pricing Engine

A deterministic reference implementation for fixed-rate, bullet-redemption bonds. It accepts normalized bond terms and a dated market zero curve, generates contractual cash flows, discounts future payments, and reports accrued interest, clean price, and dirty price. It also calculates midpoint (arc) price elasticity from two comparable demand observations as a separate analysis. Sample instruments and market curves are synthetic teaching/evaluation data, not live market quotations.

## What is implemented

- Single-instrument and batch pricing against one immutable curve snapshot.
- Input validation for identifiers, dates, currency, finite decimal values, coupon frequency, curve ordering and curve coverage.
- Backward-anchored coupon schedules; regular periods and first stubs.
- Day-count conventions:
  - `30/360`: simple 30-day-month/360-day-year convention as described for Indian G-Secs in the RBI primer (both day fields capped at 30).
  - `30/360_BOND_BASIS`: Bond Basis variant.
  - `30/360_US`: US/NASD-style month-end and February treatment.
  - `30E/360`: day-field treatment that currently uses the same both-fields-capped formula as `30/360`.
  - `ACT/360`, `ACT/365F`, `ACT/ACT_ISDA`.
  - `ACT/ACT_ICMA` for regular coupon periods and short first stubs using a notional reference period.
- A supplied annual-compounded zero/spot curve with linear interpolation of zero rates by its declared year-fraction basis; extrapolation is rejected.
- Coupon and par-principal cash flows, accrued interest, dirty price, clean price and per-100 quotations.
- Midpoint/arc price elasticity from exactly two comparable, chronological price/quantity observations.
- JSON CLI, CSV demand input, batch JSON, deterministic output and automated tests.

## Explicit scope and assumptions

The Yubi brief names market data, term-sheet conventions, day-count fractions, cash-flow schedules and price elasticity, but does not prescribe a vendor feed, input schema, curve construction method, interpolation rule, or the precise role of elasticity. This implementation therefore documents its choices:

1. Core valuation supports fixed-rate bullet bonds with principal repaid at par. Floating-rate resets, amortizing principal, callable/puttable bonds, inflation-linked structures, ex-coupon periods, taxes, default/recovery, embedded options and non-par redemption are outside this version.
2. The curve is a supplied zero-coupon spot curve in the bond's currency, with annual compounding. Rates are decimals (`0.06` = 6%). Zero rates are linearly interpolated by tenor. No extrapolation is permitted.
3. Curve `as_of` must equal bond settlement date. Each batch is priced against one such snapshot. Settlement date is needed to determine accrued interest and which payments are still future.
4. Coupon schedules are anchored backward from maturity. Short first stubs are supported. Long ACT/ACT_ICMA stubs requiring multiple quasi-coupon periods and explicit payment lags are not supported.
5. `ACT/ACT_ICMA` uses a reference coupon period and supports regular periods plus a short first stub. Long or multi-quasi-period stubs are rejected.
6. Payment dates remain on the contractual coupon dates. Business-day adjustment and holiday calendars are not applied.
7. `30/360` is the simple 30-day-month description used by the RBI G-Sec primer. `30/360_BOND_BASIS` and `30/360_US` use their respective day adjustments. `30E/360` currently shares the both-day-fields-capped formula with `30/360`; labels are explicit in input.
8. Elasticity is reported as a separate descriptive statistic. The challenge does not define how demand elasticity changes fair value, so it is not multiplied into the bond price.
9. Decimal arithmetic is used for monetary values and rates. Intermediate calculations retain precision; rounding is applied to displayed result fields only.

For actual trades or regulated valuation, the security's offer document, market rules, approved curve source, calendars and applicable regulatory directions take precedence over these sample assumptions. In particular, RBI describes 30/360 for Indian G-Secs, whereas SEBI Regulation 14 specifies Actual/Actual for covered non-convertible securities; do not assume one India-wide convention. FIMMDA's March 2026 institutional guidance also describes cases using published SLV prices or a Par/Base Yield Curve plus matrix spreads. This sample zero-curve engine is not a full implementation of that prescribed workflow.

## Project layout

```text
yubi-challenge-/
├── .gitignore
├── README.md
├── SUBMISSION.md
├── Dockerfile
├── Makefile
├── pyproject.toml
├── src/yubi_challenge/
│   ├── models.py        # validated domain objects
│   ├── conventions.py  # day-count rules
│   ├── schedule.py     # coupon schedule generation
│   ├── curve.py        # zero-curve interpolation and discounting
│   ├── pricing.py      # cash flows, accrued interest, clean/dirty price
│   ├── elasticity.py   # price-demand elasticity
│   ├── io.py           # strict JSON loading
│   └── cli.py          # command-line interface
├── sample/
│   ├── bond.json
│   ├── curve.json
│   ├── demand.csv
│   └── batch_bonds.json
├── tests/
│   └── test_engine.py
└── benchmarks/
    ├── benchmark.py
    └── REFERENCE_BENCHMARK.txt
```

## Run the sample end-to-end

From the project root:

```bash
make run
```

This reads `sample/bond.json`, `sample/curve.json`, and `sample/demand.csv`, writes `output.json`, and prints a short price summary. The single command is the main end-to-end run routine.

Run a batch against one market snapshot:

```bash
make run-batch
```

Run the automated suite (50 tests):

```bash
make test
```

Run the local single-name and 100-instrument microbenchmarks:

```bash
make benchmark
```

Install the CLI entry point:

```bash
python -m pip install -e .
yubi-challenge-price --bond sample/bond.json --curve sample/curve.json --demand-csv sample/demand.csv --output output.json
```

Docker (when a Docker Engine is running):

```bash
docker build -t yubi-challenge .
docker run --rm -v "$PWD:/app" yubi-challenge
```

The Docker image uses a fixed Python patch/minor image tag and no runtime third-party Python packages. In the latest development verification, the Docker CLI was present but its engine was not running, so container build/run was not verified.

## Input formats

### Bond JSON

See `sample/bond.json`. Monetary amounts and rates may be JSON strings or numbers; they are parsed through `Decimal`. Rates are decimal fractions: `0.0717` means 7.17%.

Required fields: `instrument_id`, `currency`, `face_value`, `coupon_rate`, `coupon_frequency`, `issue_date`, `maturity_date`, `settlement_date`, `day_count`. Additional bond fields are rejected. The sample's `"1"` and `"12"` IDs are synthetic labels, not real-market identifiers.

The maturity principal is always equal to face value. Payment dates use the contractual coupon dates without business-day adjustment.

### Zero-curve JSON

See `sample/curve.json`. Required fields: `curve_id`, `currency`, `as_of`, and `nodes`. Each node has `tenor_years` and `zero_rate`. Tenors are measured from `as_of` using the curve's `day_count` (default `ACT/365F`). Only `ANNUAL` compounding is implemented. Curve `as_of` must equal the bond's settlement date.

### Demand CSV

Required columns: `instrument_id,observation_date,price_per_100,quantity`. Exactly two chronologically ordered observations for the priced instrument are required. The result is a signed midpoint/arc elasticity and does not change bond price.

### Batch JSON

See `sample/batch_bonds.json`: a non-empty JSON array of individual bond objects. IDs must be unique and every bond must share the curve's settlement/as-of date and currency.

## Pricing identities

For future cash flows `CF_i`, annual-compounded zero rates `z(t_i)`, and curve-derived year tenors `t_i`:

```text
DF_i = 1 / (1 + z(t_i)) ** t_i
DirtyPrice = sum(CF_i * DF_i)
AccruedInterest = FaceValue * CouponRate * accrued_year_fraction
CleanPrice = DirtyPrice - AccruedInterest
PricePer100 = Price / FaceValue * 100
```

The cash-flow output retains each coupon period, contractual payment date, coupon, principal, year fraction, discount factor and present value. Top-level output includes face value, coupon/day-count metadata, curve metadata, accrued interest in currency amount and per 100 face value, and clean/dirty prices on the stated per-100 basis. Amounts and prices are formatted as decimal strings.

## Important invariants

- Same terms, curve snapshot and conventions produce the same output.
- Dirty price equals the sum of discounted future cash flows (up to displayed precision).
- Clean price plus accrued interest equals dirty price.
- Coupon accrual uses the bond day-count convention; curve tenor uses the curve day-count convention.
- Higher zero rates reduce the value of positive future cash flows, all else equal.
- Curve extrapolation, non-finite numbers, currency mismatch, curve/as-of mismatch, duplicate batch IDs and unsupported conventions fail explicitly.
- Only future payment dates are discounted from settlement.

## Performance and reproducibility

`make benchmark` reports machine information, single-instrument latency/throughput and 100-instrument batch workloads. The current development run is preserved in `benchmarks/REFERENCE_BENCHMARK.txt`, with matching figures in `SUBMISSION.md`. Results are machine-dependent microbenchmarks, not guarantees. Re-run on the final frozen commit and evaluator machine.

No runtime Python dependencies are required. The build backend is pinned in `pyproject.toml`. Python 3.11+ is required.

# Yubi Assignment 1 - High-Precision Bond Pricing Engine

This repository contains my solution for **Problem 1: High-Precision Bond Pricing Engine**. The engine accepts a bond term sheet and a dated market zero curve, generates coupon and principal cash flows, discounts future cash flows, and returns accrued interest, clean price and dirty price. It also calculates price elasticity from supplied price/quantity observations as a separate analysis.

The sample market data is synthetic. It is included to make the solution repeatable and is not presented as live market data or a market quotation.

## 1. Problem understanding

The assignment asks for a deterministic, high-throughput bond-pricing engine that handles market data, complex term-sheet conventions, day-count fractions, cash-flow schedules and price elasticity of demand. The brief does not specify a market-data vendor, API schema, curve-construction method, interpolation rule or an equation connecting elasticity to fair value. I have made those implementation choices explicit instead of assuming that they are fixed requirements from the brief.

The current implementation supports fixed-rate bullet bonds and scheduled-amortizing bonds. It uses a supplied zero curve rather than building a curve from raw market trades. Unsupported instrument features are rejected or documented; they are not silently approximated.

## 2. Repository structure

The repository follows the requested structure. The Python package is inside `src/yubi_challenge/`.

```text
yubi-challenge-/
├── benchmarks/
│   ├── REFERENCE_BENCHMARK.txt
│   └── benchmark.py
├── sample/
│   ├── batch_bonds.json
│   ├── bond.json
│   ├── curve.json
│   └── demand.csv
├── src/
│   └── yubi_challenge/
│       ├── __init__.py
│       ├── cli.py
│       ├── conventions.py
│       ├── curve.py
│       ├── elasticity.py
│       ├── io.py
│       ├── models.py
│       ├── pricing.py
│       └── schedule.py
├── tests/
│   └── test_engine.py
├── .gitignore
├── Dockerfile
├── Makefile
├── README.md
├── SUBMISSION.md
└── pyproject.toml
```

The package is imported as `yubi_challenge.*`. The Makefile sets `PYTHONPATH=src` for source-checkout commands, and the project configuration installs the same package as `yubi_challenge`, so the installed console command remains `yubi-challenge-price`.

## 3. Run the project

Use Python 3.11, 3.12 or 3.13. The runtime has no third-party dependencies. The build backend is pinned in `pyproject.toml`.

From the repository root:

```bash
make run
```

This compiles the source and prices the sample bond end to end. The output is written to `output.json`.

Other commands:

```bash
make run-batch
make test
make benchmark
make clean
```

- `make run-batch` prices the instruments in `sample/batch_bonds.json` against the same curve snapshot.
- `make test` runs the 50 discovered unittest methods in `tests/test_engine.py`. Additional edge cases are grouped as subtests so the repository keeps one test file and the requested test-method count.
- `make benchmark` runs the in-memory benchmark and reports throughput and batch latency.
- `make clean` removes generated results and Python build/cache files.

For an installed command:

```bash
python -m pip install -e .
yubi-challenge-price --bond sample/bond.json --curve sample/curve.json \
  --demand-csv sample/demand.csv --output output.json
```

For Docker, when Docker Engine is available:

```bash
docker build -t yubi-challenge .
docker run --rm -v "$PWD:/app" yubi-challenge
```

The Docker image uses `python:3.12.8-slim-bookworm`. The image definition is included, but a Docker build/run must be verified on a machine with Docker before claiming that container execution has been tested.

## 4. Input data formats

### 4.1 Bond term sheet

`sample/bond.json` is the single-instrument example. Important fields are:

| Field | Meaning |
|---|---|
| `instrument_id` | Unique security identifier used by this application |
| `currency` | Three-letter currency code |
| `face_value` | Original principal amount |
| `coupon_rate` | Annual coupon rate as a decimal, e.g. `0.0717` means 7.17% |
| `coupon_frequency` | Coupon payments per year: 1, 2, 4 or 12 |
| `issue_date` | Contractual issue date |
| `maturity_date` | Contractual maturity date |
| `settlement_date` | Date from which the remaining cash flows are valued |
| `day_count` | Explicit coupon accrual convention |

Optional term-sheet fields include business-day conventions, supplied holidays, holiday calendar ID, first/penultimate coupon dates, scheduled principal repayments and redemption price per 100 of principal. Dates use ISO `YYYY-MM-DD` format. Financial numbers are parsed as `Decimal` values.

`sample/batch_bonds.json` is a non-empty JSON array of bond term sheets. Instrument IDs must be unique. All bonds in a batch must use the same curve currency and settlement/as-of date.

### 4.2 Market zero curve

`sample/curve.json` contains a normalized zero curve. Each node contains `tenor_years` and `zero_rate`. Rates are decimals, not percentage points: `0.06` means 6%.

The curve also identifies its currency, as-of date, compounding convention, compounding frequency where needed, curve day-count basis, interpolation method, source and optional source timestamp.

Supported compounding:

- `ANNUAL`: `DF(t) = 1 / (1 + z(t)) ** t`
- `PERIODIC`: `DF(t) = (1 + z(t)/m) ** (-m*t)`
- `CONTINUOUS`: `DF(t) = exp(-z(t)*t)`

Supported interpolation is `LINEAR_ZERO_RATE` or `LINEAR_DISCOUNT_FACTOR`. Extrapolation outside the supplied curve nodes is rejected. The curve time basis is separate from the bond coupon day-count convention. The curve as-of date must match the bond settlement date in this implementation.

### 4.3 Demand observations

`sample/demand.csv` contains price/quantity observations. Required columns are `instrument_id`, `observation_date`, `price_per_100` and either `quantity_demanded` or `quantity`. Observations must belong to the priced instrument and have unique, increasing dates.

Two observations use midpoint/arc elasticity. Three or more use descriptive OLS on `ln(quantity) = intercept + beta * ln(price)` and require positive quantities. The result is descriptive, not causal, and is not applied as a multiplier to the bond's theoretical price. Quantity must represent demand or a clearly stated proxy; traded volume is not automatically demand.

## 5. Pricing method

The engine first generates contractual coupon periods. Coupon accrual boundaries are kept separate from payment dates adjusted by a business-day convention. Supplied holidays and weekends are treated as non-business days.

For each coupon period, coupon interest is calculated on the opening outstanding principal:

```text
coupon = opening_principal * coupon_rate * coupon_year_fraction
```

For scheduled amortization, principal repayments reduce outstanding principal after the coupon for that period. The scheduled repayments must reconcile to face value. The final principal amount is multiplied by `redemption_price_per_100 / 100` to calculate the redemption cash flow.

For each future cash flow `CF_i` and applicable curve discount factor `DF(t_i)`:

```text
DirtyPrice = sum(CF_i * DF(t_i))
CleanPrice = DirtyPrice - AccruedInterest
PricePer100 = Price / FaceValue * 100
```

Accrued interest is calculated from the bond's coupon convention and outstanding principal at settlement. The market curve's day-count basis is used independently to calculate curve tenors.

## 6. Main source modules

| File | Responsibility |
|---|---|
| `src/yubi_challenge/models.py` | Immutable bond, repayment and zero-curve data structures with validation |
| `src/yubi_challenge/conventions.py` | Day-count fractions and business-day adjustments |
| `src/yubi_challenge/schedule.py` | Coupon periods, explicit stub anchors and ACT/ACT ICMA quasi-coupon reference periods |
| `src/yubi_challenge/curve.py` | Curve time, compounding, interpolation and cached discount factors |
| `src/yubi_challenge/pricing.py` | Coupon/principal cash flows, accrued interest, clean/dirty prices and batch pricing |
| `src/yubi_challenge/elasticity.py` | Midpoint elasticity and descriptive log-log OLS |
| `src/yubi_challenge/io.py` | Strict JSON parsing and construction of validated models |
| `src/yubi_challenge/cli.py` | Single/batch command-line interface and atomic JSON output |

## 7. Invariants and error handling

The implementation checks the following conditions:

1. Dirty price equals the sum of discounted future cash flows.
2. Clean price plus accrued interest equals dirty price.
3. Scheduled principal repayments reconcile exactly to face value.
4. Coupon interest is based on opening outstanding principal.
5. Coupon accrual uses the bond's day-count convention; curve tenor uses the curve's day-count convention.
6. Business-day adjustment changes payment dates, not contractual accrual boundaries.
7. Batch bonds use one compatible market snapshot and unique instrument IDs.
8. The same terms, market snapshot and conventions produce the same result.
9. Invalid dates, malformed JSON/CSV, non-finite values, currency/date mismatch, unsupported conventions and curve extrapolation fail explicitly.

The test suite covers leap years, month ends, day-count variants, holidays, business-day adjustment, short/long stubs, amortization, redemption premiums, compounding, interpolation, independent numerical references, elasticity, malformed inputs and CLI behaviour.

## 8. Scope and limitations

This is a reference implementation for fixed-rate bullet and scheduled-amortizing bonds. It does not implement floating-rate resets, callable/puttable options, inflation linkage, default/recovery modelling, taxes, ex-coupon entitlement, payment lags, amortization on non-coupon dates, a live market-data vendor adapter or bootstrapping a curve from raw trades. Holidays are supplied in the input; there is no live calendar service. Curve extrapolation is rejected.

The labels `30/360`, `30E/360` and other 30/360 variants can be ambiguous across market documentation. The exact mappings are documented in `src/yubi_challenge/conventions.py`. Instrument documentation and applicable market rules take precedence over assumptions based only on currency. Unsupported cases should be rejected or implemented as a separately validated extension, not priced silently using a nearby convention.

## 9. Benchmarking

`benchmarks/benchmark.py` measures in-memory single-instrument and batch pricing without file I/O. It uses synthetic instruments and records the Python version, operating system, CPU architecture, visible logical CPU count, warm-up count, throughput, mean batch latency and P50/P95 batch latency. Batch percentiles refer to batch-call latency; normalized mean latency per instrument is reported separately.

The recorded results are in `benchmarks/REFERENCE_BENCHMARK.txt`. They are local microbenchmarks, not production guarantees. Re-run the benchmark on the frozen commit and evaluation hardware before making performance claims.

**Submission Header:** Problem 1 — High-Precision Bond Pricing Engine  
**Candidate Name:** Priyanshu Kumar Gaurav  
**Institution & Roll Identifier:** IIT DELHI | 2023CS10129  
**GitHub Repository Link:** https://github.com/priyanshugaurav25/yubi-challenge-  
**Target Commit Hash:** [0ae2f335a900f25b9ba46937291ddd25eee727a5]

## 1. Problem Definition

Question 1 asks for a deterministic bond-pricing engine covering market data, term-sheet conventions, day counts, cash-flow schedules and price elasticity. The brief does not define a vendor feed, input schema, curve construction or how elasticity should affect price, so I state those assumptions rather than treating them as assignment requirements. The engine prices fixed-rate bullet bonds and scheduled-amortizing bonds using a supplied zero curve.

## 2. Solution Approach with Use Case

1. The user provides bond terms and a zero curve as JSON, and may provide comparable price/quantity observations as CSV.
2. The engine validates the terms, market snapshot, dates, currency and supported conventions.
3. It generates coupon periods, applies the supplied business-day rules, and calculates coupon and principal cash flows.
4. It discounts future payments and returns accrued interest, clean and dirty prices, and a cash-flow breakdown. Elasticity is reported separately.

I chose JSON/CSV and a supplied curve because the brief does not prescribe a market-data format or curve-construction method. Interpolation is explicit and extrapolation is rejected so that results are reproducible.

## 3. User Interface Design

The interface is a command-line tool. `make run` builds the source and prices the sample bond; `make run-batch` prices a batch. Amortization, stub, convention and other edge cases are also covered in the automated tests. Inputs and results use JSON, while demand observations use CSV.

## 4. System Architecture & Technical Approach

The code separates models, day-count/business-day conventions, schedules, curve calculations, pricing, elasticity and input/output. Dirty price is `sum(CF_i * DF(t_i))`; clean price equals dirty price minus accrued interest. Annual, periodic and continuous compounding are supported with linear zero-rate or discount-factor interpolation. `Decimal` is used for financial calculations, with rounding at the output boundary. Batch pricing shares discount-factor and compatible schedule caches.

## 5. Invariants, Concurrency & Edge Conditions

The tests check dirty-price reconciliation, clean/dirty-price identity, principal repayment totals, opening-principal coupon accrual, schedule/payment dates, curve/currency/date consistency, no extrapolation and deterministic batch pricing. They cover day-count variants, leap years, holidays, business-day adjustments, short and long stubs, amortization, redemption premiums, negative rates, invalid inputs and elasticity. The suite has 50 discovered test methods in `tests/test_engine.py`, including grouped extension subtests. Batch pricing is single-process and uses one market snapshot.

## 6. Empirical Benchmarks & Performance Metrics

The recorded in-memory benchmark used Python 3.13.5 on Linux x86_64 with 3 visible CPUs and five warm-up batches. One sample bond (5 cash flows): 3,452.19 valuations/s, mean/P50/P95 batch latency 0.2894/0.2676/0.3960 ms. A batch of 100 sample bonds: 14,888.15 instruments/s, mean/P50/P95 batch latency 6.7159/6.5711/7.5350 ms. A batch of 100 synthetic 30-year bonds (60 cash flows each): 1,852.55 instruments/s, mean/P50/P95 batch latency 53.9773/54.2095/55.7634 ms. P50/P95 are batch-call percentiles; normalized mean latency per instrument is reported separately. These are local measurements, not production guarantees. The test suite passes 50 tests.

## 7. Trade-Off Analysis & Scalability Limits

The design favors explicit conventions and rejects unsupported inputs rather than silently approximating them. Limits include no floating-rate resets, embedded options, inflation linkage, default/recovery, tax, ex-coupon entitlement, payment lags, live vendor adapter or curve bootstrapping. Holidays must be supplied, curve extrapolation is rejected, and scheduled amortization must occur on coupon boundaries. At 10x scale, I would profile production-like workloads, parallelize independent instruments if needed, and introduce approved curve/calendar services while preserving snapshot isolation and numerical parity.

## 8. AI Assistance Audit Log

I used ChatGPT (GPT-6) as a supporting tool to understand Question 1, compare conventional JSON/CSV input formats, review code and suggest test cases. During an early AI-assisted draft, one 30/360 calculation applied a shared day adjustment too broadly across convention variants. I checked month-end and February examples and found that the results did not match the separately specified Bond Basis and US/NASD rules. I separated the convention-specific adjustments and added regression tests. I also checked an ACT/ACT ICMA long-stub case where using only one reference coupon period did not cover the full accrual interval; the schedule was changed to build a quasi-coupon reference grid and tests were added. I treated generated code as a draft and checked the financial calculations before keeping it.

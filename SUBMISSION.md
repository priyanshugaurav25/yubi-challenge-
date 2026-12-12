**Submission Header:** Problem 1 — High-Precision Bond Pricing Engine  
**Candidate Name:** [Priyanshu Kumar Gaurav]  
**Institution & Roll Identifier:** [IIT DELHI | 2023CS10129]  
**GitHub Repository Link:** [https://github.com/priyanshugaurav25/yubi-challenge-]  
**Target Commit Hash:** [50d3b4a369003ef8ea6c1a6a8ca050b474d30d87]

## 1. Problem Definition

Question 1 asks for a deterministic bond-pricing engine covering market data, term-sheet conventions, day counts, cash-flow schedules and price elasticity. I implemented pricing for fixed-rate bullet bonds using a supplied zero curve. The brief does not define input formats, curve construction or how elasticity should affect price, so I state those assumptions rather than treating them as assignment requirements.

## 2. Solution Approach with Use Case

1. The user provides bond terms and a zero curve as JSON, and may provide two demand observations as CSV.
2. The engine validates the terms and checks that bond currency and settlement date match the curve.
3. It builds the coupon schedule using the selected day-count rule and contractual coupon dates, then discounts each future cash flow.
4. It returns accrued interest, clean and dirty prices, and a cash-flow breakdown. If demand data is supplied, it reports midpoint price elasticity separately.

I chose a supplied annual-compounded zero curve with linear interpolation and no extrapolation so each result uses explicit, reproducible market inputs. Elasticity is kept separate because the brief does not specify a formula for applying it to bond value.

## 3. User Interface Design

The interface is a command-line tool. `make run` prices the sample bond, `make run-batch` prices a batch, and `make test` runs the automated tests. Inputs and results use JSON; demand observations use CSV.

## 4. System Architecture & Technical Approach

The code separates validated models, conventions, schedules, curve calculations, pricing, elasticity and input/output. For cash flow `CF_i`, zero rate `z_i` and curve tenor `t_i`, the discount factor is `DF_i = 1/(1+z_i)^t_i`. Dirty price is the sum of discounted future cash flows; clean price equals dirty price minus accrued interest. `Decimal` is used for financial calculations, with rounding at the output boundary.

## 5. Invariants, Concurrency & Edge Conditions

The tests check that dirty price reconciles to discounted cash flows and clean price plus accrued interest equals dirty price. They also cover day-count variants, leap years, short first stubs, contractual coupon dates, curve interpolation and rejected extrapolation, invalid values, currency/date mismatches, unsupported bond fields, duplicate batch IDs, zero-coupon bonds, par principal, elasticity and deterministic batch pricing. Batch pricing uses one curve snapshot and runs in a single process.

## 6. Empirical Benchmarks & Performance Metrics

The benchmark used Python 3.12.1 on Windows 11 (build 26300), AMD64 with 16 logical CPUs; the processor was reported as AMD Family 25 Model 68. It used five warm-up batches and measured in-memory pricing without file I/O. For one sample bond (5 cash flows, 2,000 valuations), throughput was 2,186.57 valuations/s; mean, P50 and P95 latency were 0.4567, 0.4153 and 0.7081 ms. For 100 sample bonds (5 cash flows each), throughput was 6,454.49 instruments/s; mean batch latency was 15.4921 ms and P50/P95 per-instrument latency was 0.1533/0.1741 ms. For 100 synthetic 30-year bonds (60 cash flows each), throughput was 861.49 instruments/s; mean batch latency was 116.0764 ms and P50/P95 per-instrument latency was 1.1505/1.2251 ms. These are local measurements, not production guarantees. The current test suite passes all 50 tests.

## 7. Trade-Off Analysis & Scalability Limits

This version supports fixed-rate bullet bonds, regular periods, short first stubs, selected day-count conventions and supplied zero curves. It uses par principal and contractual payment dates; business-day adjustment, non-par redemption, floating-rate resets, amortization, embedded options, long stubs, credit modelling and curve construction are outside scope. Batch processing is single-process. At 10× scale, I would first profile realistic workloads, then cache validated immutable curves and schedules and parallelize independent bonds, checking numerical parity with the existing tests.

## 8. AI Assistance Audit Log

I did the main design and implementation work. I used ChatGPT (GPT-6) and GitHub Copilot (Copilot SDK in VS Code) as supporting tools to understand Question 1, choose a JSON/CSV input-output format because the brief does not define one, and review code and tests. An AI-generated day-count implementation treated `30/360` and `30E/360` as the same rule and missed the US/NASD February and month-end rules, which could give incorrect coupon accruals. I separated the convention logic and added boundary tests. An earlier schedule also rejected short ACT/ACT ICMA stubs; I added reference-period handling and tests. The full suite passes 50 tests.

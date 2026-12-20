# Package Test Results — CORE39 Indicators Engine v0.8

**Date:** 2026-11-28

## Test basis

The package was executed against the user-supplied `core39_m5_activity_aware_review_v07_results.zip`, extracting the original `core39_m5_observed_continuous_all_v07.csv` (590,081 rows) and its v0.7 metadata into a clean test root. The user's Windows installation was not accessed; this is a preparation-environment integration test on the supplied archive.

## Main engine output

- Source observed rows: 590,081.
- Rows with `m1_count=5`: 510,966.
- Rows with `m1_count=1..4`: 79,115.
- Observed-stream indicator-ready rows: 582,437.
- Strict 5/5 indicator-ready rows: 503,322.
- Symbol × session streams: 156.
- Input SHA256 unchanged: True.
- No candles created; no forward-fill; no network/QUIK/orders.

## Independent QA

- Input/output rows reconcile: 590,081 / 590,081.
- Source fields preserved one-to-one.
- EMA20/EMA50, RSI14, ATR14, ATR%, Momentum10 independently recalculated and compared row-by-row.
- Observed and strict streams remain separate.
- Session classes remain separate.
- Calendar-date transitions are not interpreted as missing intraday scheduled slots.
- Summary reconciles to row-level calculations.
- Independent QA errors: 0.

Final test status: `CORE39 INDICATORS INDEPENDENT QA PASSED (0 failures)`.

A separate local run by the user is still required before accepting the package outputs into the local project or scanner research pipeline.

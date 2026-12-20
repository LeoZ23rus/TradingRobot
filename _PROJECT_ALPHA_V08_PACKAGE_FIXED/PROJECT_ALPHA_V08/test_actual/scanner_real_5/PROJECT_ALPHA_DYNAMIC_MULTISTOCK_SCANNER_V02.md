# PROJECT ALPHA — Dynamic Multi-Stock Scanner v0.2

Dataset: `20260824_20261121`
Mode: local read only; no network, no QUIK, no orders.

## Purpose and limitations

- Produces transparent technical watch scores; it does not issue BUY/SELL instructions.
- Uses only session-aware indicator rows marked `scanner_input_eligible=Y`.
- Does not use future rows; every feature is calculated from current and past observations only.
- The 252-observation ATR% percentile is calculated on a trailing window including the current row.
- Scores are heuristic research metrics, not calibrated probabilities or evidence of profitability.
- No spread/depth input is mixed into this historical scanner because the available order-book snapshots are not aligned to every historical M5 timestamp.

## Score model (0–100)

| Component | Maximum | Long-side rule | Downside-pressure rule |
|---|---:|---|---|
| EMA trend | 25 | EMA20 > EMA50 | EMA20 < EMA50 |
| Price position | 15 | Close > EMA20 | Close < EMA20 |
| EMA slopes | 15 | EMA20 and EMA50 rising over 3 eligible observations | Both falling over 3 eligible observations |
| Momentum / ATR | 20 | MOM10 / ATR14 >= 0.5: 20; >0: 10 | Symmetric negative thresholds |
| RSI regime | 15 | Most constructive from RSI 50–65 | Most constructive from RSI 35–50 |
| ATR% percentile | 10 | Trailing percentile 10–80: 10; <=95: 5; >95: 0 | Same volatility penalty |

If the current bar follows an intraday eligible-data gap, the candidate label is `DATA_GAP_REVIEW` even though diagnostic scores remain visible. Watch labels are not orders or trade approvals.

## Per-symbol summary

| Symbol | Source M5 | Indicator-ready | Scanner-ready | Long watch | Downside watch | Gap review | Latest status | Latest scores L/D |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| GAZP | 15,381 | 15,148 | 14,897 | 6,523 | 5,766 | 94 | DOWNSIDE_PRESSURE_WATCH | 15 / 75 |
| LKOH | 15,381 | 14,872 | 14,621 | 6,501 | 5,565 | 293 | DOWNSIDE_PRESSURE_WATCH | 10 / 100 |
| SBER | 15,383 | 15,183 | 14,932 | 6,409 | 5,861 | 63 | NO_CLEAR_SETUP | 40 / 65 |
| OZON | 15,380 | 14,583 | 14,332 | 6,169 | 5,447 | 450 | NO_CLEAR_SETUP | 40 / 65 |
| T | 15,384 | 15,183 | 14,932 | 6,362 | 5,852 | 64 | LONG_SETUP_WATCH | 70 / 35 |

- Total source rows retained: **76,909**

## Latest cross-sectional watchlist

| Rank | Symbol | Timestamp | Long score | Downside score | Candidate | Data lag vs latest |
|---:|---|---|---:|---:|---|---:|
| 1 | T | 2026-11-21 18:20:00 | 70 | 35 | LONG_SETUP_WATCH | 5.0 min |
| 2 | OZON | 2026-11-21 18:20:00 | 40 | 65 | NO_CLEAR_SETUP | 5.0 min |
| 3 | SBER | 2026-11-21 18:15:00 | 40 | 65 | NO_CLEAR_SETUP | 10.0 min |
| 4 | GAZP | 2026-11-21 18:05:00 | 15 | 75 | DOWNSIDE_PRESSURE_WATCH | 20.0 min |
| 5 | LKOH | 2026-11-21 18:10:00 | 10 | 100 | DOWNSIDE_PRESSURE_WATCH | 15.0 min |

## Next validation steps

1. Review scores and rank stability across multiple completed sessions.
2. Add independently validated order-book execution-cost features only after time alignment is available.
3. Test event-based outcomes and costs before developing a strategy or backtest.
4. Join the independent News-to-Price Event Study only after event scope and publication-time validation; do not treat correlation as causation.

No trading operations were performed.

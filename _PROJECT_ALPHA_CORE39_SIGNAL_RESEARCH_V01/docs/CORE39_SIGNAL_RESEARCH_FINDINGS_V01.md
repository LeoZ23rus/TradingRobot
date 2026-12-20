# CORE39 Signal Research v0.1 — findings

Dataset: `20260825_20261122`. Signal scope: weekday main continuous session, strict 5/5 M5 execution bars.

## Method

- Two independent indicator streams are compared: Observed and Strict.
- Both streams are evaluated on the exact same strict 5/5 main-session bars.
- A signal is generated at bar close; entry is the next exact 5-minute bar OPEN.
- Exit is the CLOSE of the 1/3/6/12/24th holding bar; no overnight positions.
- A missing 5-minute bar, exchange trading-date change, or incomplete forward horizon blocks the outcome.
- ATR percentile uses a trailing 252 eligible strict-main candidate bars, including current bar.
- Setups are edge-triggered (false→true), preventing a signal on every consecutive bar while setup remains true.
- Cost scenarios are 5/10/15/20/30 bp round-trip sensitivities, not verified SberInvest tariff inputs.
- Short signals are not tested in v0.1; this is a long-only research baseline.

## Strategy definitions

1. `TREND_ONLY`: EMA20 > EMA50 and Close > EMA20.
2. `TREND_RSI_50_70`: TREND_ONLY plus RSI14 in [50, 70].
3. `TREND_RSI_MOMENTUM`: previous conditions plus Momentum10 > 0.
4. `TREND_RSI_MOMENTUM_ATR_P10_P95`: previous conditions plus trailing ATR% percentile in [10, 95].

## Interpretation limits

This is an exploratory event study, not a portfolio backtest and not evidence of profitability. Event rows overlap across symbols and horizons; symbol-level non-overlap is only a sensitivity filter and does not remove cross-symbol/market-wide dependence. No p-values or optimized thresholds are reported. Costs are scenarios; spread, slippage, fees, queue position, partial fills and market impact are not simulated. The sample covers one historical window and requires out-of-sample and regime robustness checks.

See `core39_signal_summary_v01.csv` and `core39_signal_daily_summary_v01.csv` for results.

## Initial result snapshot (research run in preparation environment)

The supplied v0.8 result CSV was processed: 590,081 source rows; 281,658 strict weekday-main candidate bars across 39 symbols; sample range 2026-08-25 09:00 through 2026-11-20 18:50 Moscow/local exchange timestamps. The run emitted 437,204 valid event-outcome rows and passed the independent QA script.

The strongest gross aggregate at the 24-bar (nominal 120-minute) horizon was `TREND_RSI_MOMENTUM`: Strict raw event mean +0.05075%, but the symbol-level non-overlap subset (3,736 events) averaged only +0.03764%. After a 5 bp round-trip scenario this became −0.01236%; after 10 bp, −0.06236%. Observed raw mean was +0.05099%, while its symbol-level non-overlap mean was +0.03618% (−0.01382% after 5 bp).

Across all 40 stream × strategy × horizon aggregate combinations, the best symbol-level non-overlap mean after the 5 bp scenario was still negative (−0.01131%, Observed `TREND_RSI_50_70`, 24 bars). Therefore this first test does **not** show a positive average edge after even the lowest illustrative cost scenario. This is not a final rejection of all strategy variants: the test is one fixed historical window, long-only, uses simplified fixed cost deductions, and does not model bid/ask, slippage, market impact, actual broker fees, portfolio concurrency, or execution fills.

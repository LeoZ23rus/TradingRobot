# PROJECT ALPHA — EOD Research Engine v0.1 — run report

**Date:** 2026-12-05  
**Status:** `COMPLETED / INDEPENDENT_QA_PASS_20_OF_20`  
**Source:** `MOEX_ISS` daily candles only  
**Research-only:** no QUIK, no orders, no P&L backtest.

## Input integrity

| Check | Result |
|---|---:|
| Rows | 149,517 |
| Instruments | 39 |
| Market date range | 2007-01-09 — 2026-12-05 |
| Duplicate symbol × market_date | 0 |
| Null required OHLCV | 0 |
| Invalid basic OHLC / negative volume | 0 |
| Infinite numeric indicators | 0 |
| SHA-256 | `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0` |

## Indicator readiness

| Feature | Ready rows |
|---|---:|
| EMA200 | 141,756 |
| RSI14 | 148,971 |
| ATR14 | 149,010 |

EMA readiness reflects 200-bar warmup independently inside each symbol. RSI and ATR use their respective Wilder warmups.

## Diagnostic flags (not trades)

| Setup | Symbol-date rows flagged |
|---|---:|
| Trend momentum | 57,317 |
| Donchian55 breakout + volume ratio | 4,765 |
| RSI oversold | 3,545 |
| Trend pullback | 30,028 |
| Cross-sectional momentum top20 | 24,856 |

Flags are calculated at the close of the corresponding market_date. They are not fills, unique trade episodes, or evidence of profitability.

## Anomaly audit

- 5,873 rows carry weekend market_date; the dates were retained, not dropped. 160 unique weekend dates occur in the input.
- 44 rows have volume=0 while value>0. The source value remains unchanged; no volume was imputed.
- 10 rows have open-to-prior-close gaps at least 20% in absolute value.
- 185 rows have absolute close-to-close movement at least 20%.
- 282 rows have intraday range at least 25% of previous close.
- The latter three flag groups overlap. Their cause is unresolved: corporate action, denomination/ticker event, exceptional price move, or source issue.

## Independent QA

`eod_engine_independent_qa_v01.json`: **20/20 PASS**. Checks include source hash, row/symbol preservation, unique keys, source purity, OHLCV preservation, price logic, RSI range, ATR non-negativity, EMA/RSI/ATR warmups, prior-high no-lookahead, 44 zero-volume anomaly preservation, weekend retention, cross-sectional rank suppression below 15 names, and signal-feature completeness.

Synthetic tests: **4/4 PASS**.

## Decision

EOD indicators and market-breadth features are ready for the next research layer. **Do not run strategy P&L backtests on this raw stream yet.** MOEX source adjustment state is `UNKNOWN_RAW_EXCHANGE_CANDLES`; dividends/splits are not adjusted, the historical calendar/session class remains unresolved, and weekend trading dates must be interpreted correctly. The next gate is corporate-actions + market-calendar normalization, followed by a price-adjusted research stream and then a fixed-parameter, chronological, cost-aware portfolio backtest.

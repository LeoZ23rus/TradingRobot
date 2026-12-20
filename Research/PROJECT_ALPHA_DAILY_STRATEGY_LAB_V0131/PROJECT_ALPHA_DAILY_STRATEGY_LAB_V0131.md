# PROJECT ALPHA — DAILY STRATEGY LAB v0.1.3.2

**Status:** first exploratory research run completed; no strategy approved for trading.

## Why this work starts now

Project Alpha has completed several infrastructure and intraday research packages. Existing M5 research showed that gross returns can be overwhelmed by illustrative transaction-cost assumptions, and the tested intraday sample was short. The next priority is a long-history daily signal study, not another standalone data audit.

## Source baseline

- Source archive: `alpha_moex_universe_rank_v03_20261123.zip`
- Daily source: `market_data_sources_v01/moex_iss_d1.csv`
- SHA-256: `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`
- Rows: 149,517; symbols: 39
- Date range: 2007-01-09 through 2026-12-05
- Duplicate `(symbol, market_date)` rows: 0
- Weekend rows: 5,873
- Zero-volume / positive-value rows: 44
- Price-adjustment status: `UNKNOWN_RAW_EXCHANGE_CANDLES`

## Research design

The baseline filters to weekdays, positive OHLC, positive volume and value, and valid OHLC envelopes. This is a conservative screening rule, not an authoritative MOEX calendar.

Signals tested:

1. 20-, 60-, 120-, and 252-observation momentum
2. 12-1 momentum (252-observation return excluding the latest 21 observations)
3. 60-observation momentum divided by annualized 60-observation realized volatility
4. 5- and 20-observation reversal
5. 55-observation Donchian breakout distance
6. EMA50 / EMA200 trend spread

For each factor, forward horizons are 5, 20, and 60 subsequent valid observations. Signal is computed after close at `t`, hypothetical entry is the next observed instrument open, and exit is the close after `H` subsequent valid observations. Each date requires at least 15 instruments. Metrics are daily Spearman rank IC, equal-weight top-quintile return, bottom-quintile return, and top-minus-bottom spread.

Inference uses Newey-West/HAC standard errors with lag `H-1` and Benjamini-Hochberg adjustment across 30 factor/horizon tests, separately for RAW and event-censored samples.

## First-pass result (exploratory, not a strategy)

On the weekday-only baseline, 143,600 rows across 39 symbols remain after filters. The first promising candidate is 120-observation momentum with a 20-observation forward horizon:

- 4,832 cross-sectional dates; average 28.34 symbols/date
- Mean rank IC: 0.0724; HAC t-stat: 5.25; BH q-value: 0.000001
- Mean top-quintile forward return: +1.35% over the 20-observation holding horizon
- Mean top-minus-bottom quintile spread: +1.46% over the same horizon
- Spread HAC t-stat: 3.90; BH q-value: 0.002944
- Positive rank IC on 61.9% of dates; positive spread on 60.5% of dates
- By calendar year: positive IC in 18/20 years and positive top-bottom spread in 15/20 years

These are overlapping forward-return diagnostics, not a compounded portfolio return, CAGR, or net trading result. They do not include costs, dividends, total-return adjustments, historical universe reconstruction, or verified execution. The full sample has already been examined, so this is discovery evidence, not a pristine out-of-sample test.

A second run including all supplied weekend rows gives a similar but slightly weaker result for the same candidate: mean rank IC 0.0658, mean top-minus-bottom spread +1.33%, spread HAC t-stat 3.66, BH q-value 0.004214. This indicates the weekday filter is not solely creating the observed signal, but weekend/session treatment remains unresolved.

## Extreme-price event sensitivity

The engine flags an extreme event when absolute one-day close return, open gap, or intraday range is at least 50%. Eleven such observations are present in the weekday sample. The event-censored sensitivity excludes factor lookbacks and forward holding windows that cross these observations. This is deliberately a sensitivity, not a claim that every flagged event is bad data: some may be genuine market shocks or corporate events.

Two especially severe examples requiring source/corporate-action review:

- IRAO, 2015-01-20: one-day close return approximately +10,631.7%; open gap approximately +11,689.3%; intraday range approximately 1,393.3%.
- PHOR, 2012-03-26: one-day close return approximately -90.8%; open gap approximately -90.1%.

The event-censored 120-momentum / 20-observation candidate remains positive after this sensitivity. That reduces, but does not eliminate, concern about price-event contamination.

## Explicit limitations

- No commissions, spread, slippage, market impact, lot-size, capacity, or broker execution model.
- No dividend total-return adjustment.
- Corporate-action adjustment provenance for OHLC is unknown; this package makes no price or volume adjustments.
- No authoritative MOEX trading-calendar join.
- CORE39 is a current/survivor sample; historical constituents and delisted securities are absent, creating survivorship and selection bias.
- Overlapping forward horizons create dependence; HAC is used, but statistical significance is not proof of tradable edge.
- No live orders, no QUIK connection, no production strategy approval.

## Next research gates

1. Freeze 120-observation momentum / 20-observation horizon as a candidate, not as a selected strategy.
2. Build an event and total-return adjustment layer with evidence-backed corporate actions and dividends.
3. Reconstruct historical investable universe membership and calendar/session eligibility.
4. Conduct nested walk-forward / purged temporal validation and keep a genuinely untouched forward paper-trading period.
5. Add realistic spread, commission, slippage, market impact, lot size, liquidity and capacity constraints.
6. Compare against simple benchmarks and alternative factor families before any strategy approval.

## Change log

### v0.1.3.2 — 2026-12-07 (package V0131)
- Fixed numerical classification for `positive_ic_date_pct`: daily rank IC values strictly above `1e-12` count as positive; values in `[-1e-12, +1e-12]` are neutral. NaNs remain in the denominator and are not counted as positive, preserving the previous aggregation denominator.
- Added regression tests for machine-precision values around zero and NaN denominator behavior.
- Replaced deprecated `Series.dt.dayofweek` with `Series.dt.day_of_week`.
- No raw rank IC, forward-return, HAC, p-value, BH q-value, source-data, or trading-engine calculation was changed.
- Added the v0130 local-vs-reference reproducibility findings: all four result tables had identical schemas and keys; daily numerical differences were at floating-point precision, but the sign-based positive-IC percentage differed in 74 aggregate and 40 annual rows.
- No source data or trading engine modified.

### v0.1.3.1 — 2026-12-07
- Added extreme-price-event flags and a separate event-censored sensitivity sample.
- Added an audit export for the 11 extreme observations.
- Added first-pass discovery metrics and weekday/weekend sensitivity to this project record.
- Added a test for forward-window and factor-lookback event censoring.
- No source data or trading engine modified.


## v0130 reproducibility audit and v0131 correction

The user's Windows run was compared with the package's reference weekday run. Source SHA-256 matched exactly (`8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`); source rows (149,517), filtered research rows (143,600), symbols (39), and flagged events (11) matched. All four CSV tables had identical columns, row counts, and join keys. Numeric fields other than `positive_ic_date_pct` matched within approximately `1e-12`; observed maximum rank-IC differences were at most `4.44e-16`. The positive-IC percentage differed in 74 aggregate rows and 40 annual rows, with increments consistent with a single date's classification changing in a sample.

This is consistent with a floating-point sign-boundary issue in `(rank_ic > 0)`, not a change in the underlying signal values. v0131 introduces an explicit `1e-12` neutral band for this descriptive percentage only. The change does not modify rank IC values or inferential statistics. The percentage is now interpreted as the share of dates with rank IC strictly greater than `1e-12`; near-zero and NaN values are not counted as positive, and remain in the denominator.

**Validation status:** v0131 unit tests passed 7/7 in the package build environment. A full weekday run completed (39 symbols, 143,600 filtered rows, 11 extreme events), and the included comparator passed against the v0130 reference outputs with all unchanged numerical metrics within `1e-12`. The user-side Windows rerun remains pending.

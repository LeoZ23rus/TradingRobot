# CORE39 Cross-Sectional Momentum Research v0.1 — Findings

Date: 2026-11-28
Status: exploratory research only; no trading approval.

## Method

Strict weekday-main continuous M5 bars only, 39 symbols, 281,658 candidate bars, 63 exchange trading dates. Positive trailing returns over 6/12/24 exact contiguous bars are ranked cross-sectionally. At most 3 or 5 new positions may be opened per timestamp, with a maximum of 5 concurrent long positions. Entry is next exact M5 OPEN; exit is the 6th/12th/24th holding bar CLOSE; no overnight positions. Capital 1,000,000 RUB, cash-only, fixed target notional 200,000 RUB per position. Costs are illustrative round-trip bps.

## Results

- 18 configurations are tested at each cost level (3 lookbacks × 3 holding horizons × 2 per-timestamp entry caps).
- At 0 bps, 13/18 configurations are positive. Best: lookback 24 bars, horizon 6 bars, max 5 new positions/timestamp; +7.80% net return, 4,464 trades, max daily drawdown −5.51%.
- At 5 bps, 0/18 configurations are positive. Best: lookback 24 bars, horizon 24 bars, max 5 new positions/timestamp; −3.03% net return, 941 trades, max daily drawdown −7.92%.
- At 10/15/20/30 bps, 0/18 configurations are positive at every cost level.
- For the best 5 bps configuration, average gross trade return is +0.0343%, below the 0.05% round-trip cost assumption; average net trade return is −0.0157%.

## Interpretation

The basic relative-strength ranking contains some gross directional signal in this short sample, but its measured average trade move is not large enough to cover even the illustrative 5 bps round-trip cost. The high-turnover 24-bar lookback / 6-bar holding configuration is especially cost-sensitive. The best cost-adjusted result is still negative. This does not reject all momentum models: it rejects this simple implementation as a trade-ready candidate on this dataset and cost assumption.

## Important limitations

- Only 63 exchange trading dates; this is not an untouched holdout and not statistically conclusive.
- The 18 variants and cost scenarios create multiple-testing exposure; no model selection or significance claim is justified.
- 5 bps is not a verified broker cost. Actual bid/ask spread, commission, slippage, market impact, queue position, partial fills and liquidity capacity are not modelled.
- Corporate actions and survivorship effects require separate review.
- The CORE39 universe is not an approved live whitelist.
- Daily drawdown is calculated on realized daily P&L, not full intraday mark-to-market.

## Decision

Do not approve this strategy for paper/live trading. Preserve it as a baseline. Do not optimize it repeatedly on the same sample. Continue with volatility contraction/breakout and mean reversion as separate pre-specified families, then perform chronological holdout and multiple-testing-aware comparison.

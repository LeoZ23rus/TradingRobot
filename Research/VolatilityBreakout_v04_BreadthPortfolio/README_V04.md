# PROJECT ALPHA — Volatility Breakout Breadth Portfolio v0.4

## Variants
- BASELINE: original ranking, breakout_strength DESC then symbol ASC.
- MID_ZONE_EXCLUSION: exclude candidates where leave-signal-stock-out breadth is in (50%, 75%].
- BREADTH_RANKING: 0–25% and 75–100% tied first, 25–50% second, 50–75% third; original breakout ranking within each tier.

## Portfolio rules
- Capital: 1,000,000 RUB; limits: [3, 5, 8]; fixed slot = initial capital / cap, capped by available cash.
- Long-only, no leverage, no overnight holdings; fixed 5 bps round-trip cost.
- Entries are processed before closes at the same timestamp.

## Chronological split
- Train: 41 event dates, ending 2026-10-23.
- Test: 18 event dates, starting 2026-10-26.
- Diagnostic split only, not an untouched holdout: the breadth hypothesis was developed after seeing the full sample.

## Outputs
- portfolio_summary_v04.csv; portfolio_fills_v04.csv; portfolio_decisions_v04.csv; portfolio_daily_equity_v04.csv; breadth_portfolio_qa_v04.json.

## Limitations
No spread, slippage, market impact, lot rounding or partial fills. 5 bps is not a verified broker tariff. All strategy events in this sample are WEEKDAY_MAIN_CONTINUOUS. No QUIK connection or live orders.

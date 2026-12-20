# News Engine v0.6.0 — design and acceptance criteria

## Position in the pipeline

RSS collector → v0.5.4 dedup/classifier → v0.6 entity resolver + event routing → manually labelled validation set → issuer/sector mapping → News-to-Price event study → separately validated polarity/novelty/surprise → Risk Manager interface.

## Non-negotiable rules

- Publication timestamp and receive timestamp are preserved; timezone-naive timestamps are not silently interpreted as UTC.
- Event identity and duplicate lineage remain attached to the v0.5.4 event_id.
- A direct issuer event is routed only to validated issuer instruments.
- An unresolved halt/restriction/regulatory notice is not broadcast to the whole market.
- A bond ISIN is not treated as an equity ticker.
- Severity, classification confidence, polarity and expected return are separate concepts.
- Unknown, mixed, neutral and unresolved are legitimate outputs.
- No event direction, risk state or trade instruction is produced in v0.6.0.

## What must be measured before v0.7

1. Entity-resolution precision and recall on a human-labelled sample.
2. Ambiguous multi-security and issuer-level resolution rates.
3. Category/subtype precision and recall by source.
4. Timestamp validity and publication-to-receipt latency distributions.
5. Coverage: mapped, unresolved, no-history, and out-of-universe events.
6. News-to-price incremental value over a price-only baseline, on identical dates and instruments, net of realistic costs.

## Strategy research protocol

Compare, on the same universe and data windows:

- price-only baselines: trend/momentum, cross-sectional momentum, volatility breakout, mean reversion, and regime-conditioned variants;
- news-only event hypotheses where source/event type is precise enough;
- price + news interaction models;
- simple transparent models against regularized statistical models.

Use chronological train/validation/test partitions, purging/embargo around overlapping event horizons, walk-forward re-estimation, multiple-testing corrections, and a final untouched holdout. Evaluate after commissions, exchange fees, spread, slippage, turnover, lot size and liquidity constraints. Report return, volatility, drawdown, Sharpe/Sortino, tail loss, exposure, capacity and stability by regime. Never select a model solely by in-sample Sharpe or headline accuracy.

# Project Alpha — Daily Strategy Lab v0.1.3.1

## Purpose
Exploratory cross-sectional factor research on MOEX D1 data. This is not a trade-approved backtest.

## Run summary
- Input rows: 149,517; symbols: 39
- Source dates: 2007-01-09 — 2026-12-05
- Research rows after filters: 149,473; symbols: 39
- Weekday-only baseline: False
- Zero-volume/positive-value rows excluded: 44

## Research design
- Factors: 20/60/120/252-observation momentum, 12-1 momentum, volatility-adjusted 60-observation momentum, 5/20-observation reversal, 55-observation Donchian breakout, EMA50/EMA200 trend spread.
- Both RAW and EXTREME_EVENT_CENSORED samples are reported. The latter excludes factor lookbacks and forward windows crossing a 50% close-return, open-gap, or intraday-range event; this is a sensitivity, not an assertion that every such event is bad data.
- Horizons: 5, 20, 60 subsequent valid observations.
- Timing: factor after close t; entry next observed open; exit close after H subsequent observations.
- Cross-section: at least 15 symbols; top and bottom 20% equal-weight groups; rank IC and top-minus-bottom spread.
- Inference: Newey-West/HAC standard errors with lag H-1; Benjamini-Hochberg q-values across factor/horizon tests.

## First-pass event-censored candidates
| Factor | Horizon | Mean rank IC | Top quintile forward return | Top-bottom spread | HAC t (spread) | BH q (spread) |
|---|---:|---:|---:|---:|---:|---:|
| mom_120 | 20 | 0.0658 | 1.28% | 1.33% | 3.66 | 0.0042 |
| mom_20 | 20 | 0.0428 | 1.21% | 1.01% | 3.51 | 0.0042 |
| mom_120 | 5 | 0.0434 | 0.27% | 0.35% | 3.45 | 0.0042 |
| reversal_20 | 20 | -0.0428 | 0.22% | -1.02% | -3.50 | 0.0042 |
| vol_adjusted_mom_60 | 20 | 0.0452 | 1.09% | 0.91% | 2.97 | 0.0122 |
| mom_20 | 5 | 0.0235 | 0.26% | 0.28% | 2.95 | 0.0122 |
| vol_adjusted_mom_60 | 5 | 0.0372 | 0.22% | 0.28% | 2.94 | 0.0122 |
| reversal_20 | 5 | -0.0235 | -0.01% | -0.28% | -2.95 | 0.0122 |

Returns in the table are forward holding-period diagnostics, not portfolio CAGR or a net trading result.

## Critical limitations
- No costs, dividend total return, verified split-adjustment provenance, authoritative calendar, or historical universe reconstruction.
- CORE39 is a current survivor sample and is not a historically investable universe.
- Weekday-only is a conservative filter, not an authoritative exchange-calendar solution.
- Results are signal diagnostics only; no orders or QUIK connection.

## Outputs
- `factor_horizon_summary_v0130.csv`: aggregate factor/horizon metrics and BH q-values, separately for RAW and EXTREME_EVENT_CENSORED samples.
- `extreme_price_event_audit_v0130.csv`: flagged extreme daily price observations for review.
- `factor_yearly_stability_v0130.csv`: annual stability breakdown.
- `daily_factor_observations_v0130.csv`: date-level IC and quintile spreads.
- `daily_strategy_lab_run_summary_v0130.json`: provenance and limitations.

# CORE39 Volatility Contraction → Breakout Research v0.1 — Findings

## Status
- Preparation run: COMPLETED
- Independent QA: PASS
- Source SHA-256: `af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad`
- Source rows: 590,081
- Strict weekday-main indicator-ready rows: 279,747
- Instruments: 39
- Exchange trading dates: 63
- Date range: 2026-08-25 13:05:00 — 2026-11-20 18:50:00
- Portfolio fills across all scenarios: 15,498
- Summary configurations: 18
- Orders sent: NO; QUIK connected: NO

## Hypothesis tested
A long breakout after ATR-percentage compression, confirmed by a close above the prior N-bar high and current-bar volume relative to the preceding 20-bar median. Signal is formed at bar close; entry is next exact M5 bar open; exit at close of the 12th holding bar (nominal 60 minutes), same exchange trading date.

## Fixed protocol
- Strict weekday main continuous stream only.
- ATR% compression: current ATR% <= trailing 30th percentile of the previous 252 strict bars; minimum 60 observations.
- Breakout lookbacks: 12, 24, 48 bars.
- Volume ratio thresholds: 1.0, 1.5.
- Round-trip cost scenarios: 0, 5, 10 bps.
- Starting capital: 1,000,000 RUB; maximum 5 positions; target slot 200,000 RUB.
- Candidate ranking at a shared entry timestamp: breakout excess divided by ATR%.
- Entry at next exact M5 OPEN; exit at CLOSE of holding bar 12.
- Entries at bar OPEN are processed before same-bar CLOSE exits; an expiring position still occupies capacity at the OPEN.
- No same-symbol overlap; maximum concurrent positions = 5.
- Equity is marked to market at strict M5 closes and daily snapshots use last mark of each exchange date.

## Results

### Best configuration by cost scenario
| Round-trip cost | Best configuration | Total return | Max daily drawdown | Profit factor | Trades | Avg net trade |
|---:|---|---:|---:|---:|---:|---:|
| 0 bps | LB48_VOL1.0_H12_C0 | 6.71% | -1.88% | 1.343 | 586 | 0.0573% |
| 5 bps | LB48_VOL1.0_H12_C5 | 0.83% | -3.01% | 1.037 | 586 | 0.0073% |
| 10 bps | LB48_VOL1.0_H12_C10 | -5.02% | -6.46% | 0.804 | 586 | -0.0427% |

Positive configurations: 6/6 at 0 bps; 2/6 at 5 bps; 0/6 at 10 bps.

## Interpretation
The strongest result appears with a 48-bar breakout lookback and volume ratio threshold 1.0. At 5 bps the portfolio return is slightly positive (+0.83%), with profit factor 1.037 and annualized daily Sharpe about 0.435. This is a weak preliminary signal, not evidence of a tradable edge. At 10 bps all tested configurations are negative.

The apparent 5 bps positive result is fragile: average net trade return is only about 0.0073% (0.73 bps), and the sample contains only 63 exchange trading dates. It has not been tested on an independent holdout, and the six strategy variants are not corrected for multiple testing. No profitability claim or strategy approval is justified.

## QA
Independent checks:
{
  "input_hash_before_after_equal": true,
  "source_rows_match": true,
  "strict_rows_positive": true,
  "symbols_expected_39": true,
  "summary_rows_18": true,
  "cost_scenarios_complete": true,
  "no_orders_or_quik": true,
  "fills_count_match": true,
  "daily_count_match": true,
  "entry_after_signal_exact_5m": true,
  "exit_horizon_timing": true,
  "same_exchange_date": true,
  "gross_return_recalculation": true,
  "net_return_recalculation": true,
  "pnl_recalculation": true,
  "no_symbol_overlap": true,
  "max_positions_le_5": true,
  "ending_equity_matches_daily": true
}

## Limitations
- Only 63 trading dates; not an independent holdout.
- Long-only; short-side not tested.
- Fixed bps costs are scenarios, not confirmed broker tariffs.
- No separately modeled bid-ask spread, slippage, queue, market impact, partial fills, auction mechanics, price limits.
- Fractional-share sizing; exchange lot-size rounding not modeled.
- One fixed 60-minute holding horizon in v0.1; other horizons require a separately preregistered extension.
- Results may be sensitive to the selected 30th-percentile compression rule and fixed parameter grid.
- No QUIK connection and no orders.

## Next research step
Do not approve this version for paper trading. Keep it as a baseline. Next:
1. Expand sample with a longer historical period and preserve strict session eligibility.
2. Add realistic liquidity/spread/slippage estimates from order-book data.
3. Test a predeclared holdout period, with a multiple-testing correction.
4. Compare against matched controls and market/sector-adjusted benchmarks.
5. Test a small number of preregistered alternative horizons only after the baseline replication.

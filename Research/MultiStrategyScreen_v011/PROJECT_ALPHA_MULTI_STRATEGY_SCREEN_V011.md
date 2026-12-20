# PROJECT ALPHA — Multi-Strategy Screening v0.1.1

- Run timestamp: 2026-12-05T12:17:15
- Status: COMPLETED_WITH_DATASET_RESULTS
- Datasets completed: 2
- Dataset errors/missing paths: 0

## Dataset checks

| Dataset | Eligible rows | Ready indicators | Warm-up retained | Symbols | Sessions | Events | Date range |
|---|---:|---:|---:|---:|---:|---:|---|
| YEAR_5_SYMBOL_SESSION_AWARE | 135914 | 135839 | 75 | 5 | 1256 | 14462 | 2025-11-24 09:50:00 – 2026-11-20 18:50:00 |
| CORE39_RECENT_STRICT | 281658 | 279747 | 1911 | 39 | 2457 | 26675 | 2026-08-25 09:00:00 – 2026-11-20 18:50:00 |

## Strategy event counts

| Dataset | Strategy | Events | Skipped |
|---|---|---:|---:|
| YEAR_5_SYMBOL_SESSION_AWARE | MR_Z20_1P5_H6 | 3993 | 1581 |
| YEAR_5_SYMBOL_SESSION_AWARE | MR_Z20_2P0_H12 | 2105 | 1332 |
| YEAR_5_SYMBOL_SESSION_AWARE | MR_Z40_2P0_H12 | 1201 | 895 |
| YEAR_5_SYMBOL_SESSION_AWARE | TREND_EMA_MOM_H12 | 3275 | 2482 |
| YEAR_5_SYMBOL_SESSION_AWARE | TREND_EMA_MOM_H24 | 2136 | 3621 |
| YEAR_5_SYMBOL_SESSION_AWARE | OPEN_RANGE_6_H12 | 888 | 17 |
| YEAR_5_SYMBOL_SESSION_AWARE | OPEN_RANGE_6_H24 | 864 | 41 |
| CORE39_RECENT_STRICT | MR_Z20_1P5_H6 | 7719 | 3586 |
| CORE39_RECENT_STRICT | MR_Z20_2P0_H12 | 3863 | 2972 |
| CORE39_RECENT_STRICT | MR_Z40_2P0_H12 | 2115 | 1733 |
| CORE39_RECENT_STRICT | TREND_EMA_MOM_H12 | 6216 | 6431 |
| CORE39_RECENT_STRICT | TREND_EMA_MOM_H24 | 3720 | 8927 |
| CORE39_RECENT_STRICT | OPEN_RANGE_6_H12 | 1591 | 246 |
| CORE39_RECENT_STRICT | OPEN_RANGE_6_H24 | 1451 | 386 |

## Interpretation

- This is a first-pass event-study screen, not a portfolio backtest.
- Results from the two datasets must be interpreted separately because universe and coverage differ.
- The summed trade returns column is not portfolio return.
- Fixed bps cost scenarios do not substitute for spread/slippage/market-impact replay.
- Positive screening results require independent validation, realistic execution modeling and a frozen holdout.
- A strategy with negative net expectancy at realistic costs should be stopped, not repeatedly tuned on the same sample.

## Errors

- None.
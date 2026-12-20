# PROJECT ALPHA — Multi-Strategy Screening v0.1

- Run timestamp: 2026-12-05T00:41:46
- Status: COMPLETED_WITH_DATASET_RESULTS
- Datasets completed: 0
- Dataset errors/missing paths: 2

## Dataset checks

| Dataset | Eligible rows | Symbols | Sessions | Events | Date range |
|---|---:|---:|---:|---:|---|

## Strategy event counts

| Dataset | Strategy | Events | Skipped |
|---|---|---:|---:|

## Interpretation

- This is a first-pass event-study screen, not a portfolio backtest.
- Results from the two datasets must be interpreted separately because universe and coverage differ.
- The summed trade returns column is not portfolio return.
- Fixed bps cost scenarios do not substitute for spread/slippage/market-impact replay.
- Positive screening results require independent validation, realistic execution modeling and a frozen holdout.
- A strategy with negative net expectancy at realistic costs should be stopped, not repeatedly tuned on the same sample.

## Errors

- YEAR_5_SYMBOL_SESSION_AWARE: `ValueError("The 'low_memory' option is not supported with the 'python' engine")`
- CORE39_RECENT_STRICT: `ValueError("The 'low_memory' option is not supported with the 'python' engine")`
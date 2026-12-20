# PROJECT ALPHA — Multi-Strategy Screening v0.1

## What this does
Runs a limited, pre-registered first-pass event study on two separate local datasets:
1. `20251122_20261121` session-aware M5 indicators (the five-symbol year-window source);
2. `20260825_20261122` CORE39 strict M5 indicators (the 39-symbol recent sample).

Strategies:
- Mean Reversion: 3 fixed z-score variants.
- Time-Series Trend: 2 fixed EMA20/EMA50/Momentum10 variants.
- Opening Range: 2 fixed breakout variants using the first 6 eligible main-session bars.

Execution convention:
- Signal at bar close.
- Entry on next exact contiguous M5 bar OPEN.
- Exit at the CLOSE of the H-th holding bar.
- No forward-fill, synthetic bars, overnight positions, or overlapping same-symbol events.
- Main continuous session only.
- 5/15/30/60/66/76 bps round-trip fixed cost sensitivities.

## Run

Install dependencies if not already present:
```powershell
python -m pip install pandas numpy
```

Run:
```powershell
python "C:\New\TradingRobot\Research\MultiStrategyScreen_v01\alpha_multi_strategy_screen_v01.py"
```

The script expects the existing paths:
```text
TradingRobotData\alpha_multistock_history_v01\20251122_20261121\coverage_audit_v01\session_indicators_v02\alpha_multistock_session_indicators_v02.csv
TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv
```

To run only one data layer:
```powershell
python "...\alpha_multi_strategy_screen_v01.py" --skip-core39
python "...\alpha_multi_strategy_screen_v01.py" --skip-year
```

## Outputs
- `PROJECT_ALPHA_MULTI_STRATEGY_SCREEN_V01.md`
- `multi_strategy_screen_qa_v01.json`
- `strategy_registry_v01.json`
- event rows by dataset
- summary by fixed cost
- per-symbol results by cost
- monthly event summary

## Critical limitations
This is an event-study screening pass, not a portfolio simulator. It does not model bid/ask, slippage, impact, partial fills, latency, queue priority, liquidity capacity or cash allocation. Cost levels are proxies, not confirmation of account commissions. It does not authorize paper/live trading.

Do not optimize on the same dataset repeatedly. Negative variants should be recorded and retired or materially reformulated with a new hypothesis and an untouched validation period.

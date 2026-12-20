# PROJECT ALPHA — Multi-Strategy Screening v0.1.1 Patch QA

- Python compile: PASS
- pandas `engine='python'` / `low_memory` incompatibility removed: PASS
- Session-Aware main permission semantics checked against upstream engine (`MAIN_SESSION_AVAILABLE`): PASS
- Main session filter is exact and requires decision eligibility: PASS
- Indicator warm-up OHLC rows retained for opening-range calculation: PASS
- Trend gated by indicator-ready flag: PASS
- Duplicate `symbol/date/datetime` guard: PASS
- Positive and internally consistent OHLC guard: PASS
- Synthetic end-to-end year and CORE39-shaped datasets: PASS
- Synthetic datasets: 320 rows each; 2 symbols; 4 sessions; 120 indicator-ready; 200 warm-up retained; 16 events each; zero loader errors.
- Opening Range event timing checked against first six session bars: PASS
- Real local historical run: NOT YET EXECUTED
- Strategy profitability: NOT TESTED BY THIS PATCH QA
- Network / QUIK / real orders: none

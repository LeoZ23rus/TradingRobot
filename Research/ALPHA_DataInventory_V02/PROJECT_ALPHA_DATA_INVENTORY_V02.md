# PROJECT ALPHA — Data Inventory v0.2

- Root: `C:\New\TradingRobot\TradingRobotData`
- CSV files: 400
- Deep-scanned market/source files: 118
- Errors: 0
- Delimiters are detected (`;`, `,`, tab, `|`); date ranges are scanned only for source/market-data layers unless `--deep-all` is specified.

## Source coverage by data family

| Family | Files | Rows | Max symbols/file | Earliest | Latest |
|---|---:|---:|---:|---|---|
| CORE39 indicators | 1 | 590081 | 39.0 | 2026-08-25 07:00:00 | 2026-11-22 18:55:00 |
| M1 raw | 49 | 4690808 | 1.0 | 2025-11-24 06:59:00 | 2026-11-22 18:59:00 |
| M5 combined | 6 | 1942346 | 39.0 | 2025-11-24 06:55:00 | 2026-11-22 18:55:00 |
| M5 raw | 49 | 971173 | 1.0 | 2025-11-24 06:55:00 | 2026-11-22 18:55:00 |
| M5 session indicators | 1 | 298412 | 5.0 | 2025-11-24 06:55:00 | 2026-11-21 18:55:00 |
| MOEX daily/intraday candles | 1 | 21954 | 255.0 | 2026-08-22 00:00:00 | 2026-11-20 00:00:00 |
| News | 2 | 4015 | nan | 2026-10-01 06:05:15+00:00 | 2026-11-17 16:48:34+00:00 |
| Order book | 6 | 5576 | 39.0 | 2026-11-21 00:00:00 | 2026-11-21 16:33:39 |
| Other source | 3 | 49 | 39.0 | 2025-11-24 06:59:00 | 2026-08-25 07:00:00 |

## Files needing manual review

- `alpha_multistock_history_v01\20251122_20261121\coverage_audit_v01\session_indicators_v02\alpha_multistock_session_indicator_summary_v02.csv` — HEADER_ONLY_NO_DATE 
- `alpha_orderbook_universe_v03_excluded.csv` — HEADER_ONLY_NO_DATE 
- `alpha_orderbook_universe_v03_watchlist.csv` — HEADER_ONLY_NO_DATE 

## Interpretation limits

- Inventory is not a data-quality certification.
- A date range is only trustworthy after confirming timestamp timezone, session semantics, corporate actions and chronological ordering.
- Individual M1 files may have no symbol column; symbol is inferred from filename.
- Derived research outputs are not counted as independent raw history.
- This script makes no network calls and does not connect to QUIK or place orders.
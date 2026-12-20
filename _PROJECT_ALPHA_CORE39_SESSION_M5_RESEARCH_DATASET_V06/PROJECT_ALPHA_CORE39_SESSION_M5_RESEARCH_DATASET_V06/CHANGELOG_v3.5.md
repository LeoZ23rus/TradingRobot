# Changelog — PROJECT ALPHA master v3.5

Date: 2026-11-28

- Reviewed the uploaded MOEX raw-source audit v0.5.2 results ZIP.
- Confirmed exact-scope raw rows: 67,861; CORE39 raw rows outside expected calendar: 10,100; rows outside CORE39 universe: 554,701; partition sum: 632,662.
- Confirmed 3,354/3,354 unique symbol × calendar-date pairs PASS, 39 symbols, 86 dates, one observed ISIN per symbol and no date/ISIN/flag conflicts.
- Confirmed all three explicit MOEX admission flags (UDS/VDS/DSVS) are Y in all 3,354 expected pairs; zero N, blank or invalid flags.
- Confirmed `raw_source_rows` in the pair audit sum to 67,861; pair-level trade dates match the expected exchange trading dates.
- Corrected the previous provisional interpretation: the all-Y flag distribution is now backed by the supplied independent re-parse of all four monthly source snapshots and the source SHA256 manifest.
- Created `PROJECT_ALPHA_CORE39_SESSION_M5_RESEARCH_DATASET_V06`: separate weekday main strict baseline, UDS/VDS/DSVS sensitivity partitions and review-only auction/partial/unclassified bars.
- v0.6 code passed local synthetic full-size pipeline and 28 independent QA checks; actual user Windows run remains pending.
- No candles or indicators were regenerated; no trade or broker approval was granted.

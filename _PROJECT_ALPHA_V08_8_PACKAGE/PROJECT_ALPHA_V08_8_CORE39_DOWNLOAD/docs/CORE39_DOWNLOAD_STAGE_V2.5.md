# CORE 39 history expansion — stage plan v2.5

## Confirmed GAZP pilot

User-reported local run on 23 November 2026:

- MOEX ISS historical download: 75,961 M1 rows; 152 cached pages.
- M5: 15,296 rows; 15,114 complete; 182 incomplete.
- Independent history quality audit: PASS, 0 errors.
- Coverage Audit: PASS. 182 partial M5 classified: 86 opening-auction boundaries, 63 closing-auction boundaries, 33 continuous-session partials. 196 timestamp gaps classified. 33 unresolved intraday gaps remain explicit review flags (1 in continuous session, 32 in DSWD continuous session); they are not silently deleted or automatically called feed defects.
- Session-Aware v0.2.1: PASS; 15,296 overlay rows, 15,114 decision eligible.
- Session Indicators v0.2.1: 15,114 eligible, 15,065 ready, 49 warm-up, 182 non-eligible.
- Independent Session Indicators QA v0.2.1: PASS, 0 errors. Indicators independently recomputed from decision-eligible continuous-session bars, non-eligible rows have blank indicators, no future bars used.

## CORE 39 download logic

Use dynamic watchlist rows where `universe_tier=CORE_LIQUIDITY`. Expected 39 unique SECIDs. Include GAZP in the `--symbols` list even though it is already complete, because the history engine builds aggregate M5, indicator CSVs, summary and metadata from the symbols passed to the invocation. The engine will load GAZP's 152-page cache, recognize the final short page (461 rows) as complete, and should not repeat HTTP calls for GAZP. It rebuilds its per-symbol CSV outputs from the local cached pages, then downloads/resumes other symbols.

`CORE39_HISTORY_DOWNLOAD_AND_QA.ps1` performs preflight, runs the history engine for all 39, validates metadata symbol count, then runs independent history QA for all 39. Logs are saved in the dataset `logs` folder. The script uses `request-delay=0.5` and does not run two downloads in parallel.

## Resume safety

If interrupted, leave `raw_m1_pages` intact and rerun the same script. The history engine validates contiguous page offsets and resumes from the next page. A previously completed page is not overwritten. Do not launch concurrent copies.

## Not included in this stage

Coverage Audit, Session-Aware, Session Indicators and final independent session-indicator QA for all 39 will be a separate stage after all 39 history files pass independent history QA. Preserve the existing GAZP-only `session_indicators_v021` pilot output by backing it up before the all-39 indicator output is generated; the indicator engine intentionally refuses to overwrite existing output files.

## Safety

This is data construction and validation only. It does not identify profitable setups, approve trading, connect to QUIK, or send orders.

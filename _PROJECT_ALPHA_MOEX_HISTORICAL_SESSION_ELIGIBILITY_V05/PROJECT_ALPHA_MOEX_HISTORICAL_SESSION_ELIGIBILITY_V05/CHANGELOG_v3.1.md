# PROJECT ALPHA — changelog v3.1

Date: 27 November 2026

## Inputs reviewed

User-provided archive `core39_data_quality_gate_v04_results_20261127.zip` was fully inspected. All 8 expected files were present.

## v0.4 output analysis added to master

- Reconciled 1,420 active-session gap events with >=5 missing M1 slots.
- Reconciled 8,914 total absent minute slots across those 1,420 events.
- Split: 1,136 weekend DSVS, 279 weekday normal, 5 holiday DSVS.
- Found 11 events with >=15 missing M1 slots.
- Confirmed 84,886 partial M5 rows: 78,378 active-session partials and 6,508 auction/session-boundary partials.
- Identified concentration of gaps and partial M5 by instrument; SNGS/FLOT stand out and require special review, but are not labelled feed failures.
- Confirmed all 39 historical per-instrument eligibility template rows remain unverified.

## Official source research

The official MOEX Appendix to Additional Conditions for Stock Market Trading provides the daily security code, ISIN, calendar/trading dates, and Y/N admission flags for УДС, ВДС, and ДСВД. An archive page is also published. ISS data access can have authentication requirements; the package avoids assuming anonymous access.

## New package

`PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05.zip`

- Local processor for official dated CSV/TXT/XML/XLSX/XLSM snapshots and ZIP containers.
- Expected crosswalk: 39 symbols × 86 active calendar dates = 3,354 symbol/date pairs.
- Exact date and ISIN checks; duplicate conflicts unresolved.
- No source row is never inferred as N.
- No network calls, credentials, candle changes, indicator recalculation, or orders.
- Main and independent QA self-tests passed; local synthetic empty-source and partial-source pipeline tests passed.

## Project status

CORE39 Data Quality Gate v0.4 remains complete with independent QA PASS. Historical per-instrument admission is not yet verified. No cleaned M5 candidate or indicator recalculation is produced by this package. Next: obtain dated MOEX official source snapshots and run the v0.5 local crosswalk.

# PROJECT ALPHA — changelog v3.2

Date: 27 November 2026

## User-provided CSV diagnostics reviewed

The user ran a read-only diagnostic against all four monthly files:
- `stock_dra_trade_params_2026-08.csv`
- `stock_dra_trade_params_2026-09.csv`
- `stock_dra_trade_params_2026-10.csv`
- `stock_dra_trade_params_2026-11.csv`

Observed identical preamble/schema:
1. first physical line: `dra_trade_params`;
2. second physical line: blank;
3. third physical line: actual semicolon-delimited header.

The header uses the exact MOEX field names `tradedate`, `trade_session_date`, `secid`, `isin`, `allow_morning_session`, `allow_evening_session`, and `allow_weekend_session`.

## Root cause

The v0.5 alias registry did not map:
- `tradedate` to the calendar date;
- `trade_session_date` to the exchange trading date.

Because header discovery requires both dates plus security identity, it could not identify the true header. The parser therefore returned zero source rows despite four present monthly files. The prior QA did not test manifest parse-row consistency and incorrectly allowed this zero-row source ingestion to remain labelled partial. No official flag was inferred and all 3,354 pairs remained unresolved, so the result was safe but unusable.

## v0.5.1 hotfix

- Added the two missing English field aliases.
- CSV header discovery now scans up to 50 leading lines and requires the full schema, supporting the table-name and blank lines in MOEX exports.
- Zero parseable source rows with files present now produce `OFFICIAL_SOURCE_FILES_UNPARSEABLE`.
- Independent QA now reconciles manifest file count, per-file parse statuses, parsed-row total, source hash count, and ingest status. It no longer treats “files present + zero parsed rows” as a normal partial ingest.
- Output filenames retain `_v05` for compatibility; metadata version is `0.5.1`.

## Tests executed in the build environment

1. Main self-test: PASS; exact MOEX three-line preamble and 22-column real header shape used in the synthetic fixture.
2. Main parser mapped `tradedate`, `trade_session_date`, `secid`, ISIN and all three Y/N flags correctly.
3. Full synthetic crosswalk: 39 symbols × 86 dates = 3,354 rows; 3,354 verified; 0 unresolved; status `OFFICIAL_SNAPSHOT_INGEST_COMPLETE`.
4. Independent QA on that full synthetic crosswalk: PASS, 0 failures.
5. Empty source folder: `WAITING_FOR_OFFICIAL_SOURCE_SNAPSHOTS`; independent QA PASS.
6. Present but invalid source file: `OFFICIAL_SOURCE_FILES_UNPARSEABLE`; independent QA PASS and parse diagnostic retained.

**Limitation:** the full crosswalk fixture is synthetic and proves parser/pipeline mechanics only. The four actual MOEX monthly files have not yet been reprocessed by the user with v0.5.1. No real historical eligibility result is claimed yet.

## Safety

No changes to source CSVs; no network or credential use; no raw M1/M5 mutation; no synthetic market candles; no indicator recalculation; no orders. Missing or unparseable input remains unresolved and is never inferred as `N`.

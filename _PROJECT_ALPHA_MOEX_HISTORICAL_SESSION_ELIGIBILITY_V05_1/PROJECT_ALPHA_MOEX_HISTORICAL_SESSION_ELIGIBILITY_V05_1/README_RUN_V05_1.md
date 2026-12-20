# PROJECT ALPHA — MOEX Historical Session Eligibility v0.5.1

## Purpose

Hotfix for v0.5 local intake of official MOEX monthly/daily stock trading-parameter exports. It fixes the real monthly CSV schema discovered in the user's four downloaded files.

## Root cause found from the four user's actual files

All four files begin with this three-line structure:

1. `dra_trade_params` — table name;
2. blank line;
3. the actual semicolon-delimited field header.

The actual header contains, among others:

`tradedate;trade_session_date;...;secid;isin;...;allow_morning_session;allow_evening_session;allow_weekend_session;...`

The v0.5 parser did not have the aliases `tradedate` and `trade_session_date`. Therefore it failed to recognize the real header and returned zero parsed rows even though files were present.

MOEX's archive format defines `tradedate` as the calendar day and `trade_session_date` as the trading day. Keep both values; the second must be reconciled to the existing session calendar.

Official source pages:
- https://www.moex.com/ru/iratraderesults
- https://www.moex.com/ru/iratraderesultsarchive

## What changed in v0.5.1

- Added English field aliases `tradedate` → calendar day and `trade_session_date` → exchange trading day.
- The CSV parser scans the first 50 lines and selects the row containing the complete required schema; a table-name line and a blank line before the header are supported.
- If supported files are present but no records can be parsed, status is `OFFICIAL_SOURCE_FILES_UNPARSEABLE`, not `OFFICIAL_SNAPSHOT_INGEST_PARTIAL`.
- Added manifest count reconciliation to independent QA: file count, parsed row totals, files parsed successfully, files with parse/schema issues, and hash-manifest count.
- Output CSV/JSON filenames retain the `_v05` suffix for compatibility with existing scripts. Metadata version is `0.5.1`.
- The existing source snapshot folder and identity mapping are preserved. No need to download the four files again.

## Important: existing snapshots stay in place

The user's downloaded source files already belong here:

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\moex_historical_session_eligibility_v05\source_snapshots`

Do not move, rename, edit, or re-download them for this hotfix.

## Run on Windows

Put `PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05_1.zip` in `C:\New\TradingRobot`, then run:

```powershell
$Zip = "C:\New\TradingRobot\PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05_1.zip"
$Extract = "C:\New\TradingRobot\_PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05_1"

if (-not (Test-Path $Zip)) { throw "Hotfix ZIP not found: $Zip" }
Expand-Archive -LiteralPath $Zip -DestinationPath $Extract -Force

$Runner = Get-ChildItem $Extract `
    -Filter "RUN_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05_1.ps1" `
    -File -Recurse | Select-Object -First 1
if (-not $Runner) { throw "v0.5.1 Runner not found" }

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$($Runner.FullName)"
$RunExitCode = $LASTEXITCODE
if ($RunExitCode -ne 0) { throw "MOEX ELIGIBILITY V0.5.1 FAILED: $RunExitCode" }
```

The runner reads the same existing source snapshots and writes refreshed crosswalk outputs to:

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\moex_historical_session_eligibility_v05`

## Expected console diagnostics

The v0.5.1 runner prints:
- official source file count;
- number of source files parsed successfully;
- number of files with parse/schema issues;
- parsed source row count;
- verified and unresolved symbol/date pairs;
- status and independent QA results.

For a usable source set, expected status is `OFFICIAL_SNAPSHOT_INGEST_PARTIAL` while some of the 3,354 expected rows remain unresolved, or `OFFICIAL_SNAPSHOT_INGEST_COMPLETE` only when all 3,354 pairs reconcile. If files are present but zero rows are parseable, the status is `OFFICIAL_SOURCE_FILES_UNPARSEABLE` and the manifest explains the issue.

## QA and interpretation

A QA `PASS` checks structure, counts, file manifest, hashes, date/identity/flag reconciliation, and the no-inferred-N rule. It does not prove the correctness of MOEX's original records, and it does not approve trading.

A symbol/date pair is verified only if:
1. calendar date matches the expected date;
2. official trading date matches the Session-Aware calendar;
3. `secid` and ISIN identify one instrument for that date;
4. all three session flags are explicit `Y` or `N`;
5. duplicate records do not conflict.

Missing rows or blank flags remain unresolved, never `N`.

No network, credentials, raw market-data modification, candle creation, indicator recalculation, or orders are used.

## Package-generated output files

- `moex_source_file_manifest_v05.csv`
- `eligibility_daily_v05.csv`
- `eligibility_by_symbol_v05.csv`
- `eligibility_coverage_by_date_v05.csv`
- `eligibility_unresolved_rows_v05.csv`
- `core39_identity_observed_v05.csv`
- `moex_historical_session_eligibility_meta_v05.json`
- `MOEX_HISTORICAL_SESSION_ELIGIBILITY_FINDINGS_V05.md`

Other expected-date and identity-mapping files are retained.

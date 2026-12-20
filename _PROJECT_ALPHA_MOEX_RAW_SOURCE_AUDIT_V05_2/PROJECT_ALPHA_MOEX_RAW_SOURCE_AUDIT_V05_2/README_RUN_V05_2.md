# PROJECT ALPHA — MOEX Raw Source Independent Audit v0.5.2

## Goal
Independently re-read the four original MOEX monthly `stock_dra_trade_params_*.csv` snapshots and compare every expected CORE39 calendar-date pair against the existing v0.5.1 derived table. This specifically checks the surprising v0.5.1 result that all 3 session flags are `Y` for all 3,354 expected pairs.

## Inputs (read-only)
`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\moex_historical_session_eligibility_v05`

Required files inside that folder:
- `expected_calendar_days_v05.csv`
- `core39_symbols_v05.csv`
- `eligibility_daily_v05.csv`
- `moex_source_file_manifest_v05.csv`
- `source_snapshots\stock_dra_trade_params_2026-08.csv`
- `source_snapshots\stock_dra_trade_params_2026-09.csv`
- `source_snapshots\stock_dra_trade_params_2026-10.csv`
- `source_snapshots\stock_dra_trade_params_2026-11.csv`

The raw monthly files use the MOEX preamble: first line `dra_trade_params`, second line blank, third line the semicolon-delimited column header. The audit checks and skips this preamble explicitly.

## Run
1. Place this ZIP in `C:\New\TradingRobot`.
2. Extract it to `C:\New\TradingRobot\_PROJECT_ALPHA_MOEX_RAW_SOURCE_AUDIT_V05_2`.
3. Run in PowerShell:

```powershell
$Zip = "C:\New\TradingRobot\PROJECT_ALPHA_MOEX_RAW_SOURCE_AUDIT_V05_2.zip"
$Extract = "C:\New\TradingRobot\_PROJECT_ALPHA_MOEX_RAW_SOURCE_AUDIT_V05_2"
Expand-Archive -LiteralPath $Zip -DestinationPath $Extract -Force
$Runner = Get-ChildItem $Extract -Filter "RUN_MOEX_RAW_SOURCE_AUDIT_V05_2.ps1" -File -Recurse | Select-Object -First 1
if (-not $Runner) { throw "Runner not found" }
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$($Runner.FullName)"
if ($LASTEXITCODE -ne 0) { throw "MOEX raw source audit failed: $LASTEXITCODE" }
```

## Outputs
Written separately to:
`...\20260825_20261122\moex_historical_session_eligibility_raw_audit_v05_2`

Files:
- `moex_raw_pair_audit_v05_2.csv` — one row per expected symbol/date pair, source record counts, ISIN, trade date, raw flags and differences against v0.5.1;
- `moex_raw_symbol_flag_summary_v05_2.csv` — per-symbol session flags and raw pair coverage;
- `moex_raw_flag_distribution_v05_2.csv` — pair-level Y/N/blank distribution;
- `moex_raw_file_manifest_v05_2.csv` — row counts, preamble checks and SHA256 per source file;
- `moex_raw_source_audit_meta_v05_2.json` — reconciliation totals and final status;
- `MOEX_RAW_SOURCE_AUDIT_FINDINGS_V05_2.md` — readable report.

## Acceptance criteria
- 4 source snapshots parsed; monthly source file hashes match v0.5.1 manifest;
- raw row counts reconcile to the v0.5.1 file manifest;
- all 39 × 86 expected pairs found exactly once in the derived table;
- source raw row counts match `source_record_count` in every pair;
- source `secid`, unique ISIN, `tradedate`, `trade_session_date`, and all three Y/N flags match the v0.5.1 row;
- no per-pair flag disagreement across repeated source records;
- raw-row partition totals reconcile.

Any discrepancy returns `REVIEW_REQUIRED`; missing/blank flags are never converted to `N`. A PASS validates independent source/output agreement; it is not a liquidity assessment or trading approval.

## Safety
No network, credentials, QUIK, orders, candle generation or source mutation. Only the new v0.5.2 audit output folder is written. The original MOEX snapshots and v0.5.1 outputs remain untouched.

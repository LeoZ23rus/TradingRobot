# PROJECT ALPHA — MOEX Historical Session Eligibility v0.5

## Purpose

Build a historical, per-instrument, per-calendar-day crosswalk for MOEX stock-market admission to:
- morning additional session (УДС / `allow_morning_session`);
- evening additional session (ВДС / `allow_evening_session`);
- weekend additional session (ДСВД / `allow_weekend_session`).

The crosswalk must be sourced from official MOEX dated snapshots. It must not infer admission from the existence of candles, current instrument status, or a general exchange calendar.

## Official source basis

MOEX's page "Приложение к Дополнительным условиям проведения торгов на рынке акций" lists calendar day, trading day, security trading code, ISIN, and the three Y/N admission flags:
- Current daily page: https://www.moex.com/ru/iratraderesults
- Archive page: https://www.moex.com/ru/iratraderesultsarchive

MOEX separately documented publication of the next-day securities listing through ISS and stated that the securities-listing endpoints became authenticated from 20 February 2021. This package therefore does not assume that arbitrary historical ISS downloads are anonymously accessible and does not request or store user credentials. See: https://www.moex.com/n32225

Use only dated historical snapshots that visibly contain the relevant source fields. A current/latest snapshot is not a substitute for a historical snapshot.

## What the package does

- Reads the existing Session-Aware v0.3 calendar (90 calendar dates, 86 active session dates).
- Reads the existing v0.4 CORE39 symbol list (39 symbols).
- Creates a folder for official MOEX source snapshots.
- Accepts CSV/TXT/XML/XLSX/XLSM files and ZIP containers holding supported files.
- Maps English or Russian field headings for calendar day, trading day, trading code, ISIN, and all three Y/N flags.
- Supports a single consolidated export or multiple daily files.
- Reconciles every expected pair: 39 instruments × 86 active calendar dates = 3,354 rows.
- Verifies the official trading day against the Session-Aware calendar.
- Rejects ambiguous ISINs, conflicting duplicate rows, missing/invalid flags, and missing source records.
- Missing official records remain unresolved; they are never converted to `N`.
- Writes a source manifest and SHA256 hashes.
- Runs independent output QA.

## What it does not do

- Does not connect to MOEX or the network.
- Does not request or store MOEX credentials.
- Does not change source snapshots, v0.3/v0.4 outputs, or raw M1/M5 archives.
- Does not create candles or recalculate indicators.
- Does not infer `N` from a missing row.
- Does not approve trading eligibility, liquidity, a strategy, or any ticker for trading.
- Does not turn current eligibility into historical eligibility.

## Required local inputs

Already present from previous stages:

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_session_aware_v03\moex_session_calendar_20260825_20261122_v03.csv`

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_data_quality_gate_v04\symbol_data_quality_triage_v04.csv`

## How to obtain the source snapshots

1. Open the official MOEX archive page: https://www.moex.com/ru/iratraderesultsarchive
2. Locate the dated "Приложение к Дополнительным условиям проведения торгов на рынке акций" snapshots covering calendar dates 2026-08-25 through 2026-11-22.
3. Download CSV or XML files (or ZIP archives containing these files). A consolidated export for the whole requested period is also accepted.
4. Confirm the source file contains all of these fields: `Календарный день`, `Торговый день`, `Торговый код ценной бумаги`, `ISIN`, admission to УДС (Y/N), admission to ВДС (Y/N), admission to ДСВД (Y/N).
5. Put the downloaded files in:

`...\moex_historical_session_eligibility_v05\source_snapshots\`

The first run creates this directory and the expected-date manifest. If MOEX requires login/subscription for a particular archived file, download it through the user's own MOEX session. Do not paste passwords, cookies, or tokens into chat or into project files.

If only a current/latest file is available, do not use it to fill historical dates. Send the error or available file list instead; the source path must be resolved before flags are called historical.

## Optional identity mapping

The first run creates:

`core39_identity_mapping_v05.csv`

Usually ticker + unique ISIN in each dated official snapshot is enough. If the source contains more than one ISIN for a ticker, fill `expected_isin` for that symbol using the existing verified instrument master. Do not guess an ISIN. The parser will leave ambiguous rows unresolved until this is resolved.

## Run

Put `PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05.zip` in `C:\New\TradingRobot`, extract it, and run:

```powershell
$Zip = "C:\New\TradingRobot\PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05.zip"
$Extract = "C:\New\TradingRobot\_PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05"
Expand-Archive -LiteralPath $Zip -DestinationPath $Extract -Force
$Runner = Get-ChildItem $Extract -Filter "RUN_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05.ps1" -File -Recurse | Select-Object -First 1
if (-not $Runner) { throw "Runner not found" }
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$($Runner.FullName)"
if ($LASTEXITCODE -ne 0) { throw "MOEX historical session eligibility v0.5 failed" }
```

The runner uses Python 3.15 and standard-library modules only.

## First-run expectation

If `source_snapshots` is empty, the program still prepares the 3,354-row expected crosswalk and the identity template. Status will be `WAITING_FOR_OFFICIAL_SOURCE_SNAPSHOTS`; independent QA should pass while all flags stay blank and unresolved. Add official files and rerun after collection.

## Output

`...\moex_historical_session_eligibility_v05\`

- `expected_calendar_days_v05.csv`
- `core39_symbols_v05.csv`
- `core39_identity_mapping_v05.csv`
- `core39_identity_observed_v05.csv`
- `moex_source_file_manifest_v05.csv`
- `eligibility_daily_v05.csv`
- `eligibility_by_symbol_v05.csv`
- `eligibility_coverage_by_date_v05.csv`
- `eligibility_unresolved_rows_v05.csv`
- `moex_historical_session_eligibility_meta_v05.json`
- `MOEX_HISTORICAL_SESSION_ELIGIBILITY_FINDINGS_V05.md`

## Acceptance criteria

A symbol/date pair is verified only when:
1. a source record exists for the exact calendar date and ticker;
2. one unique ISIN is identified (or matched to an explicitly supplied expected ISIN);
3. official trading day equals the v0.3 exchange trading date;
4. all three official flags parse as `Y` or `N`;
5. duplicate source records do not conflict on identity, trading date, or flags.

A verified `N` is a negative admission flag from the official record. A missing record, blank flag, bad date, or ambiguous identity is unresolved—not `N`.

Even a fully reconciled eligibility crosswalk does not approve a strategy or instrument for live trading. It only establishes historical session admission for downstream research partitions.

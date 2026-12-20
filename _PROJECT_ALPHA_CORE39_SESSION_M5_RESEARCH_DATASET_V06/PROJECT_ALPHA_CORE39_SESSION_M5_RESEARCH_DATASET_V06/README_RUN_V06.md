# PROJECT ALPHA — CORE39 Session-Aware M5 Research Dataset v0.6

## Goal

Build session-separated M5 research datasets from the existing CORE39 M5 source, the v0.4 incomplete-M5 policy and the independently audited MOEX session-eligibility crosswalk (v0.5.2).

This is a read-only transformation. It classifies existing M5 rows; it does not create bars or infer missing prices.

## Confirmed prerequisites

The supplied MOEX raw-source audit v0.5.2 reports:

- 39 instruments × 86 active calendar dates = 3,354 verified pairs;
- every pair has one observed ISIN and a matching exchange trading date;
- all explicit `allow_morning_session`, `allow_evening_session`, and `allow_weekend_session` values are `Y`;
- no `N`, blank/invalid flag, pair conflict or source-manifest/hash issue;
- 632,662 raw source rows reconcile into 554,701 rows outside CORE39, 10,100 CORE39 rows outside the target calendar, and 67,861 exact-scope CORE39 rows.

The flags establish the instrument's historical admission to the additional sessions. They do not establish actual trading activity, liquidity, broker account access, spread or execution quality.

## Required input files

The project history root:

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122`

1. M5 source:
   `combined\alpha_multistock_m5_v01.csv`
2. Data-quality policy:
   `core39_data_quality_gate_v04\partial_m5_policy_v04.csv`
3. Pair-level official eligibility audit:
   `moex_historical_session_eligibility_raw_audit_v05_2\moex_raw_pair_audit_v05_2.csv`

Expected source sizes/coverage:
- M5 source: 595,852 rows;
- v0.4 partial-M5 policy: 84,886 rows;
- complete-M5 complement: 510,966 rows;
- pair audit: 3,354 rows, 39 symbols and 86 calendar dates.

The script supports common aliases for the M5 symbol, datetime and OHLCV columns. It aborts without producing candidate files if required input columns or row counts do not match.

## Official session schedule used

The 39 CORE39 instruments have explicit `Y` on the three additional-session admission flags throughout this research window. For securities admitted to UDS, the MOEX schedule is:

**Weekdays**
- UDS opening auction: 06:50:00–06:59:59;
- UDS continuous period: 07:00:00–08:59:59;
- main continuous period: 09:00:00–18:54:59;
- main closing auction: 18:55:00–18:59:30;
- VDS continuous period: 19:00:01–23:49:59.

**Weekend/holiday DSVS**
- opening auction: 09:50:00–09:59:59;
- continuous DSVS period: 10:00:00–18:59:59.

Official references:
- MOEX morning session and schedule for UDS-admitted stocks: https://www.moex.com/msn/stocks-morning
- MOEX weekend session: https://www.moex.com/s3935
- MOEX admission flag definitions: https://www.moex.com/ru/iratraderesultsarchive

M5 `datetime` is treated as the **start of the five-minute bucket**, consistent with the timestamp convention in the existing partial-M5 policy and its M1 offsets. The classifier only uses the session schedule above; bars outside the known windows are marked unclassified and withheld from all candidate datasets.

## Output files

Written to:

`...\20260825_20261122\core39_session_m5_research_v06`

- `core39_m5_all_classified_v06.csv` — every M5 source row, with calendar date, exchange trading date, session class, eligibility flags and quality label;
- `core39_m5_weekday_main_strict_v06.csv` — complete weekday main continuous bars only; this is the primary strict research baseline;
- `core39_m5_weekday_uds_sensitivity_v06.csv` — complete weekday UDS continuous bars, separately;
- `core39_m5_weekday_vds_sensitivity_v06.csv` — complete weekday VDS continuous bars, separately;
- `core39_m5_dsvs_sensitivity_v06.csv` — complete weekend/holiday DSVS continuous bars, separately;
- `core39_m5_auction_partial_unclassified_review_v06.csv` — all partial M5 bars plus auction and unclassified bars;
- `core39_m5_symbol_session_summary_v06.csv` — per-symbol/session counts;
- `core39_session_m5_meta_v06.json` — row counts, flags, paths, input hashes and run metadata;
- `CORE39_SESSION_M5_FINDINGS_V06.md` — readable findings.

## Quality rules

- The 84,886 M5 keys in the v0.4 policy are marked partial; all other M5 rows are complete by policy complement. No row is modified to fill missing minutes.
- Auction bars are never included in continuous-session candidate files.
- The strict baseline includes only complete M5 bars from the weekday main continuous period.
- UDS, VDS and DSVS remain separate sensitivity partitions.
- Every classified M5 bar must match a `PASS` pair in the v0.5.2 audit.
- No duplicate `symbol × datetime` M5 keys are allowed.
- All 595,852 source M5 records must reconcile to the classified table.
- All 84,886 partial policy records must match the M5 source.
- SHA256 hashes of the M5 source, partial policy and eligibility pair audit must remain unchanged.

## Run

1. Put this ZIP in `C:\New\TradingRobot`.
2. Extract to `C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_SESSION_M5_RESEARCH_DATASET_V06`.
3. Run:

```powershell
$Zip = "C:\New\TradingRobot\PROJECT_ALPHA_CORE39_SESSION_M5_RESEARCH_DATASET_V06.zip"
$Extract = "C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_SESSION_M5_RESEARCH_DATASET_V06"
Expand-Archive -LiteralPath $Zip -DestinationPath $Extract -Force
$Runner = Get-ChildItem $Extract -Filter "RUN_CORE39_SESSION_M5_DATASET_V06.ps1" -File -Recurse | Select-Object -First 1
if (-not $Runner) { throw "Runner not found" }
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$($Runner.FullName)"
if ($LASTEXITCODE -ne 0) { throw "CORE39 M5 Dataset v0.6 failed: $LASTEXITCODE" }
```

If the M5 source is not at the standard path, the runner reports the expected path and stops. Do not rename or manually edit the raw source; send the actual filename/header so the input mapping can be corrected.

## Safety and interpretation

- No network or credentials.
- No QUIK connection.
- No orders.
- No candle generation, interpolation or forward-fill.
- No modification of raw M1/M5 or existing indicator files.
- The output is a research dataset, not a trading signal approval.
- Indicators are not recalculated in this stage. The next stage is independent session-specific indicator QA, not live execution.

# PROJECT ALPHA — CORE39 Data Quality Gate v0.4

## Purpose
Read-only triage of the user's Session-Aware Coverage v0.3 output for 39 MOEX equities.

## What the package does
- Reconstructs the complete review queue for all `ACTIVE_SESSION_NO_M1_BAR` events with at least 5 missing M1 minute slots.
- Reconciles why v0.3's 500-row queue is only a subset.
- Marks 15+ missing slots as priority 1 and 5–14 as priority 2 (triage labels, not feed-error labels).
- Adds a provisional policy field to all 84,886 partial M5 records.
- Builds per-symbol quality triage and an unverified per-instrument historical session-eligibility template.
- Performs independent output QA and compares SHA256 hashes of all v0.3 input files before and after.

## What it does not do
- Does not edit v0.3 input files or raw M1/M5 archives.
- Does not create, fill, interpolate or alter candles.
- Does not recalculate indicators.
- Does not connect to network or QUIK.
- Does not send orders.
- Does not approve any symbol or strategy for trading.

## Expected environment
- Windows PowerShell
- Python `py -3.15` (same interpreter already used in PROJECT ALPHA)
- pandas/numpy not required; scripts use Python standard library only.

## Run

Put `PROJECT_ALPHA_CORE39_DATA_QUALITY_GATE_V04.zip` in:
`C:\New\TradingRobot`

Extract and run:

```powershell
$Zip = "C:\New\TradingRobot\PROJECT_ALPHA_CORE39_DATA_QUALITY_GATE_V04.zip"
$Extract = "C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_DATA_QUALITY_GATE_V04"

Expand-Archive -LiteralPath $Zip -DestinationPath $Extract -Force

$Runner = Get-ChildItem $Extract -Filter "RUN_CORE39_DATA_QUALITY_GATE_V04.ps1" -File -Recurse |
    Select-Object -First 1

if (-not $Runner) { throw "Runner not found" }

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$($Runner.FullName)"
if ($LASTEXITCODE -ne 0) { throw "CORE39 Data Quality Gate v0.4 failed" }
```

`ExecutionPolicy Bypass` applies only to the child PowerShell process. It does not persistently change the system policy.

## Output location

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_data_quality_gate_v04`

Expected outputs:
- `m1_active_session_gap_review_all_5plus_v04.csv`
- `m1_active_gap_triage_by_calendar_v04.csv`
- `symbol_data_quality_triage_v04.csv`
- `partial_m5_policy_v04.csv`
- `session_class_policy_v04.csv`
- `instrument_session_eligibility_template_v04.csv`
- `core39_data_quality_gate_meta_v04.json`
- `CORE39_DATA_QUALITY_GATE_FINDINGS_V04.md`

## Review priority semantics
- `PRIORITY_1_REVIEW_15PLUS`: investigate first.
- `PRIORITY_2_REVIEW_5_TO_14`: investigate after priority 1.
- `ROUTINE_1_TO_4_MISSING_SLOTS`: keep cause unresolved; not put into long-gap queue.

These are workload prioritization labels, not claims about missing-data cause.

## Important next gate
Fill the session-eligibility crosswalk from official, effective-dated MOEX records for each symbol and date range:
- DSVS admission
- UDS admission
- VDS admission
- valid_from / valid_to
- source and verification date

Only after this can weekday morning, weekday evening, and DSVS rows be treated as confirmed eligible windows per instrument. The current template deliberately leaves these flags blank.

# PROJECT ALPHA — CORE39 M5 Activity-Aware Review v0.7

## Purpose

Review the v0.6 M5 partition without treating `m1_count < 5` as proof that an observed M5 record is corrupted. The value `m1_count` is the number of source M1 rows contributing to an observed M5 interval. It is an observation-density field, not a direct data-integrity verdict, not trade count, and not a liquidity score.

The package preserves two parallel views:

1. **Observed continuous-session M5 bars** — every M5 row that already exists in the v0.6 classified source, including rows with 1–4 source M1 rows.
2. **Strict 5/5 reference** — the existing subset with `m1_count == 5`, retained only as a conservative sensitivity reference.

No M5 rows are synthesized. No empty scheduled bucket is forward-filled. No source file is modified. No network/QUIK connection or order is used.

## Input

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_session_m5_research_v06\core39_m5_all_classified_v06.csv`

Python 3.15 and pandas are expected, consistent with the current PROJECT ALPHA environment.

## Run

1. Copy `PROJECT_ALPHA_CORE39_M5_ACTIVITY_AWARE_REVIEW_V07.zip` to `C:\New\TradingRobot`.
2. Extract it to `C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_M5_ACTIVITY_AWARE_REVIEW_V07`.
3. Run from PowerShell:

```powershell
$Extract = "C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_M5_ACTIVITY_AWARE_REVIEW_V07"
$Runner = Join-Path $Extract "RUN_CORE39_M5_ACTIVITY_AWARE_REVIEW_V07.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Runner
```

The runner performs the main self-test, processes the actual v0.6 file, runs the independent QA self-test and then checks the produced output.

## Output

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_m5_activity_aware_review_v07`

Expected files:

- `core39_m5_observed_continuous_all_v07.csv` — all already-observed M5 records in UDS, weekday main, VDS and DSVS continuous sessions; includes M1 sub-bar coverage, cause-unresolved labels and elapsed time since the prior observed bar.
- `core39_m5_missing_scheduled_buckets_v07.csv` — nominal continuous-session 5-minute buckets without an M5 row; no price or candle is created.
- `core39_m5_activity_profile_by_symbol_session_v07.csv` — 39 × 4 symbol/session profile.
- `core39_m5_activity_profile_by_session_v07.csv` — four session-level totals.
- `core39_m5_m1_subbar_count_distribution_v07.csv` — distribution of 1–5 M1 source rows per observed continuous M5.
- `core39_m5_activity_review_meta_v07.json` — counts, input hash and safety flags.
- `CORE39_M5_ACTIVITY_AWARE_FINDINGS_V07.md` — generated findings.

## Interpretation rules

- `m1_count == 5` means five M1 source rows were present in the five-minute interval.
- `m1_count` from 1 to 4 means fewer M1 rows were present. This may reflect no trade in one or more minutes, source incompleteness, or another cause. v0.7 does not decide which.
- A scheduled bucket without an M5 row is recorded as `UNRESOLVED_NO_M5_ROW_OBSERVED`.
- Do not interpret `m1_subbar_coverage_ratio_v07` as number of deals, traded volume, or a complete liquidity metric.
- Do not use the 5/5 subset as the sole strategy baseline without checking selection bias across symbols and sessions.
- Do not approve a strategy or live trading from this dataset partition.

## Important

The existing v0.6 strict and sensitivity CSV files are not changed. This package creates a separate activity-aware view to compare with the strict 5/5 reference.

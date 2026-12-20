# PROJECT_ALPHA_CORPORATE_ACTIONS_EVIDENCE_REGISTER_V0132

Version: 0.1.3.2

This package builds a source-backed evidence overlay for the five corporate-action seed events already present in the v0129 audit. It does **not** claim full CORE39 event coverage and does not adjust OHLCV.

## Inputs
Use the existing local output folder:
`C:\New\TradingRobot\TradingRobotData\corporate_actions_completeness_v0129`

Required files:
- known_action_seed_registry_v0129.csv
- scale_regime_transition_candidates_v0129.csv
- corporate_action_coverage_status_v0129.csv
- security_id_lineage_carryforward_v0129.csv

## Run
```powershell
$project = "C:\New\TradingRobot\Research\PROJECT_ALPHA_CORPORATE_ACTIONS_EVIDENCE_REGISTER_V0132"
$input = "C:\New\TradingRobot\TradingRobotData\corporate_actions_completeness_v0129"
$output = "C:\New\TradingRobot\TradingRobotData\corporate_actions_evidence_register_v0132"

python "$project\src\build_corporate_actions_evidence_register_v0132.py" `
  --input-dir $input `
  --output-dir $output

if ($LASTEXITCODE -ne 0) { throw "v0132 failed." }
```

## Tests
```powershell
python -m unittest discover -s "$project\tests" -v
if ($LASTEXITCODE -ne 0) { throw "v0132 tests failed." }
```

## Safety gates
- 5 events have primary-source evidence: GMKN, PLZL, T, TRNFP, VTBR.
- 4 are splits and 1 is a consolidation.
- No historical adjustment factors are applied.
- No price splice is approved.
- No backtest approval is granted.
- Dividend history and total-return reconstruction remain out of scope.
- CORE39 corporate-action completeness remains UNKNOWN.

The source market data and trading engine are untouched.

The tracked five-row register was reconstructed from the V0128 source
(`SPLIT_ACTIONS`, `PROJECT_ALPHA_MASTER.md`) and the V0132 changelog.
Confirmation status is inherited from that research. The blank registrar
dates are unknown. No price adjustments are authorized by this register.

# PROJECT_ALPHA_DIVIDEND_SOURCE_PROBE_V0133

Version 0.1.3.3. Uses Python standard library only.

## Run in PowerShell
```powershell
$project = "C:\New\TradingRobot\Research\PROJECT_ALPHA_DIVIDEND_SOURCE_PROBE_V0133"
$outputDir = "C:\New\TradingRobot\TradingRobotData\dividend_source_probe_v0133"
python -m unittest discover -s "$project\tests" -v
if ($LASTEXITCODE -ne 0) { throw "v0133 tests failed." }
python "$project\src\probe_moex_dividends_v0133.py" --output-dir "$outputDir"
if ($LASTEXITCODE -ne 0) { throw "v0133 probe failed." }
```

## Outputs
- `dividend_source_probe_summary_v0133.csv`
- `dividend_source_schema_v0133.csv`
- `raw_responses\` with one JSON response per symbol
- `run_summary_v0133.json`
- `RUN_REPORT_DIVIDEND_SOURCE_PROBE_V0133.md`

## Safety gates
`DATA` does not prove completeness. `EMPTY_RESPONSE` does not prove no dividends. No missing data is converted to zero. No total-return series or backtest approval is produced. No market data is changed.

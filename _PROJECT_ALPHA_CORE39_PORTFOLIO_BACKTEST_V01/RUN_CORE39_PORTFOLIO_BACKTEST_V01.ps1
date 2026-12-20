$ErrorActionPreference = "Stop"
$Root = "C:\New\TradingRobot"
$Package = Join-Path $Root "_PROJECT_ALPHA_CORE39_PORTFOLIO_BACKTEST_V01"
$InputCsv = Join-Path $Root "TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv"
$Output = Join-Path $Root "TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_portfolio_backtest_v01"
$Python = Join-Path $Package "alpha_core39_portfolio_backtest_v01.py"
$QA = Join-Path $Package "alpha_core39_portfolio_backtest_v01_quality.py"
if (!(Test-Path $InputCsv)) { throw "Input CSV not found: $InputCsv" }
if (Test-Path $Output) {
    $Existing = Get-ChildItem -LiteralPath $Output -Force -ErrorAction SilentlyContinue
    if ($Existing) { throw "Refusing to overwrite non-empty output directory: $Output" }
} else { New-Item -ItemType Directory -Path $Output | Out-Null }
$Expected = "AF014184D7FCE853F4A264C2CBBDF5209353C60CD390C6D45FE405BA65FBA5AD"
$Actual = (Get-FileHash -LiteralPath $InputCsv -Algorithm SHA256).Hash
if ($Actual -ne $Expected) { throw "Input SHA256 mismatch. Expected $Expected ; got $Actual" }
py -3.15 $Python --input $InputCsv --output $Output --initial-capital 1000000 --max-positions 5
if ($LASTEXITCODE -ne 0) { throw "Portfolio backtest failed with exit code $LASTEXITCODE" }
py -3.15 $QA --output $Output --max-positions 5
if ($LASTEXITCODE -ne 0) { throw "Independent QA failed with exit code $LASTEXITCODE" }
Write-Host "CORE39 PORTFOLIO BACKTEST v0.1 COMPLETE. Output: $Output" -ForegroundColor Green

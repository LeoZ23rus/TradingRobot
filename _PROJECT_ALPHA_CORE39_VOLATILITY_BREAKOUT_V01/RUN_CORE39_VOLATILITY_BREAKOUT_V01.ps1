$ErrorActionPreference = "Stop"
$Package = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $Package
$DataRoot = Join-Path $ProjectRoot "TradingRobotData"
$Input = Join-Path $DataRoot "alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv"
$Output = Join-Path $DataRoot "alpha_multistock_history_v01\20260825_20261122\core39_volatility_breakout_v01"
if (-not (Test-Path $Input)) { throw "Required CORE39 v0.8 input not found: $Input" }
if (Test-Path $Output) {
    $Existing = Get-ChildItem -LiteralPath $Output -Force -ErrorAction SilentlyContinue
    if ($Existing) { throw "Output folder is not empty; refusing to overwrite: $Output" }
} else {
    New-Item -ItemType Directory -Path $Output | Out-Null
}
$Python = "py"
& $Python -3.15 (Join-Path $Package "Python\alpha_core39_volatility_breakout_v01.py") --input $Input --output $Output
if ($LASTEXITCODE -ne 0) { throw "Volatility Breakout engine failed: $LASTEXITCODE" }
& $Python -3.15 (Join-Path $Package "Python\alpha_core39_volatility_breakout_v01_quality.py") --input $Input --output $Output
if ($LASTEXITCODE -ne 0) { throw "Independent QA failed: $LASTEXITCODE" }
Write-Host "CORE39 VOLATILITY BREAKOUT v0.1 AND INDEPENDENT QA COMPLETED."

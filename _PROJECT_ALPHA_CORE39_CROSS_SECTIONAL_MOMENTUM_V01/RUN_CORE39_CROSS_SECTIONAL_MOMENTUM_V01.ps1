$ErrorActionPreference = "Stop"
$Package = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $Package
$Python = "py"
$Input = Join-Path $ProjectRoot "TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv"
$Output = Join-Path $ProjectRoot "TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_cross_sectional_momentum_v01"
$Main = Join-Path $Package "Python\alpha_core39_cross_sectional_momentum_v01.py"
$QA = Join-Path $Package "Python\alpha_core39_cross_sectional_momentum_v01_quality.py"
if (-not (Test-Path -LiteralPath $Input)) { throw "Input file not found: $Input" }
if (Test-Path -LiteralPath $Output) {
    $Existing = Get-ChildItem -LiteralPath $Output -Force
    if ($Existing.Count -gt 0) { throw "Refusing to overwrite non-empty output folder: $Output" }
}
Write-Host "=============================================================="
Write-Host "PROJECT ALPHA - CORE39 CROSS-SECTIONAL MOMENTUM v0.1"
Write-Host "Project root: $ProjectRoot"
Write-Host "=============================================================="
& $Python -3.15 $Main --self-test
if ($LASTEXITCODE -ne 0) { throw "Self-test failed with exit code $LASTEXITCODE" }
& $Python -3.15 $Main --input $Input --output $Output
if ($LASTEXITCODE -ne 0) { throw "Research run failed with exit code $LASTEXITCODE" }
& $Python -3.15 $QA --input $Input --output $Output
if ($LASTEXITCODE -ne 0) { throw "Independent QA failed with exit code $LASTEXITCODE" }
Write-Host "CORE39 CROSS-SECTIONAL MOMENTUM v0.1 AND INDEPENDENT QA COMPLETED."

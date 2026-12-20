$ErrorActionPreference = "Stop"

$Root = "C:\New\TradingRobot"
$Dataset = Join-Path $Root "TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
$Input = Join-Path $Dataset "core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv"
$Output = Join-Path $Dataset "core39_signal_research_v01"
$Script = Join-Path $PSScriptRoot "Python\alpha_core39_signal_research_v01.py"
$Quality = Join-Path $PSScriptRoot "Python\alpha_core39_signal_research_v01_quality.py"

Write-Host "========== PROJECT ALPHA CORE39 SIGNAL RESEARCH V0.1 ==========" -ForegroundColor Cyan
if (-not (Test-Path -LiteralPath $Input -PathType Leaf)) { throw "Input v0.8 CSV not found: $Input" }
if (-not (Test-Path -LiteralPath $Script -PathType Leaf)) { throw "Research script not found: $Script" }
if (-not (Test-Path -LiteralPath $Quality -PathType Leaf)) { throw "QA script not found: $Quality" }
if (Test-Path -LiteralPath $Output) { throw "Output already exists; refusing to overwrite: $Output" }

py -3.15 $Script --input $Input --output $Output
$Code = $LASTEXITCODE
if ($Code -ne 0) { throw "Signal Research failed: exit code $Code" }

py -3.15 $Quality --input $Input --output $Output
$Code = $LASTEXITCODE
if ($Code -ne 0) { throw "Independent Signal Research QA failed: exit code $Code" }

Write-Host "CORE39 SIGNAL RESEARCH V0.1 COMPLETED AND QA PASSED" -ForegroundColor Green
Write-Host "Output: $Output" -ForegroundColor Green

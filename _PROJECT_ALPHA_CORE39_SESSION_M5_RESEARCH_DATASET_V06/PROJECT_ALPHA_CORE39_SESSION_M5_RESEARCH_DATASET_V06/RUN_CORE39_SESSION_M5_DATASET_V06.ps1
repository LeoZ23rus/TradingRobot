param(
    [string]$ProjectRoot = "C:\New\TradingRobot"
)

$ErrorActionPreference = "Stop"
$History = Join-Path $ProjectRoot "TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
$Package = Split-Path -Parent $MyInvocation.MyCommand.Path
$Main = Join-Path $Package "Python\alpha_core39_session_m5_dataset_v06.py"
$QA = Join-Path $Package "Python\alpha_core39_session_m5_dataset_v06_quality.py"
$Output = Join-Path $History "core39_session_m5_research_v06"

Write-Host "`n========== CORE39 SESSION-AWARE M5 DATASET V0.6 SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $Main --self-test
if ($LASTEXITCODE -ne 0) { throw "Main self-test failed: $LASTEXITCODE" }

Write-Host "`n========== BUILD SESSION-AWARE M5 DATASETS ==========" -ForegroundColor Cyan
py -3.15 $Main --history "$History"
if ($LASTEXITCODE -ne 0) { throw "Dataset build failed: $LASTEXITCODE" }

Write-Host "`n========== INDEPENDENT QA SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $QA --self-test
if ($LASTEXITCODE -ne 0) { throw "QA self-test failed: $LASTEXITCODE" }

Write-Host "`n========== INDEPENDENT OUTPUT QA ==========" -ForegroundColor Cyan
py -3.15 $QA --output "$Output"
if ($LASTEXITCODE -ne 0) { throw "Independent output QA failed: $LASTEXITCODE" }

Write-Host "`nCORE39 SESSION-AWARE M5 DATASET V0.6 COMPLETED" -ForegroundColor Green
Write-Host "Output: $Output" -ForegroundColor Green
Write-Host "Input M5, partial policy and pair audit remain read-only." -ForegroundColor Green

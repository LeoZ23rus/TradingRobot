$ErrorActionPreference = "Stop"
$History = "C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
$Package = $PSScriptRoot
$Main = Join-Path $Package "Python\alpha_core39_m5_activity_review_v07.py"
$QA = Join-Path $Package "Python\alpha_core39_m5_activity_review_v07_quality.py"
$InputFile = Join-Path $History "core39_session_m5_research_v06\core39_m5_all_classified_v06.csv"
$Output = Join-Path $History "core39_m5_activity_aware_review_v07"

if (-not (Test-Path $InputFile)) { throw "Input not found: $InputFile" }
if (-not (Test-Path $Main)) { throw "Main script not found: $Main" }
if (-not (Test-Path $QA)) { throw "QA script not found: $QA" }

Write-Host "`n========== CORE39 M5 ACTIVITY-AWARE REVIEW V0.7 SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $Main --self-test
if ($LASTEXITCODE -ne 0) { throw "Main self-test failed" }

Write-Host "`n========== CORE39 M5 ACTIVITY-AWARE REVIEW V0.7 RUN ==========" -ForegroundColor Cyan
py -3.15 $Main --input $InputFile --output $Output
if ($LASTEXITCODE -ne 0) { throw "Main v0.7 run failed" }

Write-Host "`n========== INDEPENDENT QA SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $QA --self-test
if ($LASTEXITCODE -ne 0) { throw "Independent QA self-test failed" }

Write-Host "`n========== INDEPENDENT OUTPUT QA ==========" -ForegroundColor Cyan
py -3.15 $QA --output $Output
if ($LASTEXITCODE -ne 0) { throw "Independent output QA failed" }

Write-Host "`nCORE39 M5 ACTIVITY-AWARE REVIEW V0.7 COMPLETED SUCCESSFULLY" -ForegroundColor Green
Write-Host "Output: $Output" -ForegroundColor Green

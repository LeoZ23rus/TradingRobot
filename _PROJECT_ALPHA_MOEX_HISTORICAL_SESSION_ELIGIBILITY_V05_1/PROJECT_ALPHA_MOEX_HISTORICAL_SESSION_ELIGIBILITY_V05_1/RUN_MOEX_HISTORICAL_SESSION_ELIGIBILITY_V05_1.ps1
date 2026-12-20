$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Main = Join-Path $ProjectRoot "Python\alpha_moex_historical_session_eligibility_v05_1.py"
$QA = Join-Path $ProjectRoot "Python\alpha_moex_historical_session_eligibility_v05_1_quality.py"
$History = "C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
$Output = Join-Path $History "moex_historical_session_eligibility_v05"

Write-Host "`n========== MOEX HISTORICAL SESSION ELIGIBILITY V0.5.1 SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $Main --self-test
if ($LASTEXITCODE -ne 0) { throw "Main self-test failed" }

Write-Host "`n========== MOEX HISTORICAL SESSION ELIGIBILITY V0.5.1 RUN ==========" -ForegroundColor Cyan
py -3.15 $Main --history-dir $History --output-dir $Output
if ($LASTEXITCODE -ne 0) { throw "Eligibility intake run failed" }

Write-Host "`n========== INDEPENDENT QA SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $QA --self-test
if ($LASTEXITCODE -ne 0) { throw "QA self-test failed" }

Write-Host "`n========== INDEPENDENT OUTPUT QA ==========" -ForegroundColor Cyan
py -3.15 $QA --output-dir $Output
if ($LASTEXITCODE -ne 0) { throw "Independent output QA failed" }

Write-Host "`nALL MOEX HISTORICAL SESSION ELIGIBILITY V0.5.1 STAGES COMPLETED" -ForegroundColor Green
Write-Host "Output: $Output" -ForegroundColor Green
Write-Host "Source snapshots: $Output\source_snapshots" -ForegroundColor Yellow
Write-Host "No network/credentials. Raw data not modified. No candles or orders created." -ForegroundColor Yellow

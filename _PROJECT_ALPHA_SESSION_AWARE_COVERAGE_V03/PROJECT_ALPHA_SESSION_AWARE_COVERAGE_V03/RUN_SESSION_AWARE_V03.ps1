param(
    [string]$HistoryDir = "C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Main = Join-Path $PSScriptRoot "Python\alpha_multistock_session_aware_coverage_v03.py"
$QA = Join-Path $PSScriptRoot "Python\alpha_multistock_session_aware_coverage_v03_quality.py"

if (-not (Test-Path $Main)) { throw "Main Python script not found: $Main" }
if (-not (Test-Path $QA)) { throw "QA Python script not found: $QA" }
if (-not (Test-Path $HistoryDir)) { throw "History directory not found: $HistoryDir" }

Write-Host "`n========== SESSION-AWARE COVERAGE V0.3 SELF-TEST ==========" -ForegroundColor Cyan
& py -3.15 $Main --self-test
if ($LASTEXITCODE -ne 0) { throw "Main self-test failed" }

Write-Host "`n========== SESSION-AWARE COVERAGE V0.3 RUN ==========" -ForegroundColor Cyan
& py -3.15 $Main --history-dir $HistoryDir
if ($LASTEXITCODE -ne 0) { throw "Session-aware classification failed" }

Write-Host "`n========== INDEPENDENT QA SELF-TEST ==========" -ForegroundColor Cyan
& py -3.15 $QA --self-test
if ($LASTEXITCODE -ne 0) { throw "QA self-test failed" }

Write-Host "`n========== INDEPENDENT OUTPUT QA ==========" -ForegroundColor Cyan
& py -3.15 $QA --history-dir $HistoryDir
if ($LASTEXITCODE -ne 0) { throw "Independent QA failed" }

Write-Host "`nALL SESSION-AWARE V0.3 STAGES COMPLETED" -ForegroundColor Green
Write-Host "Output: $HistoryDir\coverage_session_aware_v03" -ForegroundColor Green

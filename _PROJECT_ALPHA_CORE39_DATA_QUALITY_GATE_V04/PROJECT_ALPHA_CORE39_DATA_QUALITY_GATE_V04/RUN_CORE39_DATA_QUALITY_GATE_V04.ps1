param(
    [string]$HistoryDir = "C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122",
    [string]$OutputDir = ""
)

$ErrorActionPreference = "Stop"
$Main = Join-Path $PSScriptRoot "Python\alpha_core39_data_quality_gate_v04.py"
$QA = Join-Path $PSScriptRoot "Python\alpha_core39_data_quality_gate_v04_quality.py"

if (-not (Test-Path $Main)) { throw "Main Python script not found: $Main" }
if (-not (Test-Path $QA)) { throw "QA Python script not found: $QA" }
if (-not (Test-Path $HistoryDir)) { throw "History directory not found: $HistoryDir" }

Write-Host "`n========== CORE39 DATA QUALITY GATE V0.4 SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $Main --self-test
if ($LASTEXITCODE -ne 0) { throw "Main self-test failed: exit code $LASTEXITCODE" }

Write-Host "`n========== CORE39 DATA QUALITY GATE V0.4 RUN ==========" -ForegroundColor Cyan
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    py -3.15 $Main --history-dir "$HistoryDir"
} else {
    py -3.15 $Main --history-dir "$HistoryDir" --output-dir "$OutputDir"
}
if ($LASTEXITCODE -ne 0) { throw "Main run failed: exit code $LASTEXITCODE" }

Write-Host "`n========== INDEPENDENT QA SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $QA --self-test
if ($LASTEXITCODE -ne 0) { throw "QA self-test failed: exit code $LASTEXITCODE" }

Write-Host "`n========== INDEPENDENT OUTPUT QA ==========" -ForegroundColor Cyan
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    py -3.15 $QA --history-dir "$HistoryDir"
} else {
    py -3.15 $QA --history-dir "$HistoryDir" --output-dir "$OutputDir"
}
if ($LASTEXITCODE -ne 0) { throw "Independent output QA failed: exit code $LASTEXITCODE" }

Write-Host "`nALL CORE39 DATA QUALITY GATE V0.4 STAGES COMPLETED" -ForegroundColor Green
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    Write-Host "Output: $HistoryDir\core39_data_quality_gate_v04"
} else {
    Write-Host "Output: $OutputDir"
}

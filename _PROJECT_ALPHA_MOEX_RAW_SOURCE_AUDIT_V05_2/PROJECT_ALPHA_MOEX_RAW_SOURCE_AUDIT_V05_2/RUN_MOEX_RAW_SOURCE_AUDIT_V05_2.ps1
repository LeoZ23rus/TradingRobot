$ErrorActionPreference = "Stop"
$History = "C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
$Eligibility = Join-Path $History "moex_historical_session_eligibility_v05"
$Output = Join-Path $History "moex_historical_session_eligibility_raw_audit_v05_2"
$Main = Join-Path $PSScriptRoot "Python\alpha_moex_eligibility_raw_audit_v05_2.py"
$QA = Join-Path $PSScriptRoot "Python\alpha_moex_eligibility_raw_audit_v05_2_quality.py"

Write-Host "`n========== MOEX RAW SOURCE AUDIT V0.5.2 SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $Main --self-test
if ($LASTEXITCODE -ne 0) { throw "Main self-test failed" }

if (-not (Test-Path $Eligibility)) { throw "Eligibility v0.5.1 folder not found: $Eligibility" }
if (-not (Test-Path (Join-Path $Eligibility "source_snapshots"))) { throw "Source snapshots folder not found" }

Write-Host "`n========== MOEX RAW SOURCE AUDIT V0.5.2 RUN ==========" -ForegroundColor Cyan
py -3.15 $Main --history-dir $History --eligibility-dir $Eligibility --output-dir $Output
$MainExit = $LASTEXITCODE
if ($MainExit -ne 0) { throw "Raw source audit returned exit code $MainExit" }

Write-Host "`n========== INDEPENDENT QA SELF-TEST ==========" -ForegroundColor Cyan
py -3.15 $QA --self-test
if ($LASTEXITCODE -ne 0) { throw "QA self-test failed" }

Write-Host "`n========== INDEPENDENT OUTPUT QA ==========" -ForegroundColor Cyan
py -3.15 $QA --output-dir $Output
$QAExit = $LASTEXITCODE
if ($QAExit -ne 0) { throw "Independent QA returned exit code $QAExit" }

Write-Host "`nMOEX RAW SOURCE AUDIT V0.5.2 COMPLETED" -ForegroundColor Green
Write-Host "Output: $Output"

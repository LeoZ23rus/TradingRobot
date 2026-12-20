$ErrorActionPreference = "Stop"
$Root = "C:\New\TradingRobot"
$Fix = "$Root\_PROJECT_ALPHA_V08_6_QA_METADATA_FIX"
$Qa = "$Root\Python\alpha_moex_session_indicators_v021_quality.py"

if (!(Test-Path "$Fix\Python\alpha_moex_session_indicators_v021_quality.py")) { throw "Patch QA script missing" }
Copy-Item "$Fix\Python\alpha_moex_session_indicators_v021_quality.py" $Qa -Force

Write-Host "========== QA PATCH SELF-TEST ==========" -ForegroundColor Cyan
python $Qa --self-test
if ($LASTEXITCODE -ne 0) { throw "QA patch self-test failed" }

Write-Host "========== FINAL GAZP SESSION INDICATOR QA ==========" -ForegroundColor Cyan
python $Qa --date-key 20260825_20261122 --symbols GAZP
if ($LASTEXITCODE -ne 0) { throw "Final GAZP indicator QA failed" }

$ErrorActionPreference = "Stop"
$Root = "C:\New\TradingRobot"
$Package = "$Root\_PROJECT_ALPHA_V08_7_QA_JSON_HOTFIX"
$Fix = "$Package\PROJECT_ALPHA_V08_7_QA_JSON_HOTFIX"
$Qa = "$Root\Python\alpha_moex_session_indicators_v021_quality.py"

if (!(Test-Path "$Fix\Python\alpha_moex_session_indicators_v021_quality.py")) { throw "Hotfix file missing" }
if (!(Test-Path "$Root\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_audit_v01\session_indicators_v021\alpha_multistock_session_indicators_v021.csv")) { throw "Existing session indicator output missing; refusing to run" }

Copy-Item $Qa "$Qa.before_json_hotfix" -Force
Copy-Item "$Fix\Python\alpha_moex_session_indicators_v021_quality.py" $Qa -Force

Write-Host "========== QA JSON HOTFIX SELF-TEST ==========" -ForegroundColor Cyan
python $Qa --self-test
if ($LASTEXITCODE -ne 0) { throw "QA self-test failed" }

Write-Host "========== FINAL GAZP SESSION INDICATOR QA ==========" -ForegroundColor Cyan
python $Qa --date-key 20260825_20261122 --symbols GAZP
if ($LASTEXITCODE -ne 0) { throw "Final GAZP indicator QA failed" }

$ErrorActionPreference = "Stop"
$Root = "C:\New\TradingRobot"
$PythonDir = "$Root\Python"
$Data = "$Root\TradingRobotData"
$DateKey = "20260825_20261122"
$History = "$Data\alpha_multistock_history_v01\$DateKey"

$Required = @(
    "$PythonDir\alpha_moex_multistock_history_v01_quality.py",
    "$PythonDir\alpha_moex_session_aware_v021.py",
    "$PythonDir\alpha_moex_session_indicators_v021.py",
    "$PythonDir\alpha_moex_session_indicators_v021_quality.py",
    "$Data\alpha_moex_instrument_master_v01.csv",
    "$Data\alpha_moex_liquidity_calendar_v02.csv",
    "$History\raw_m1\GAZP_m1.csv",
    "$History\m5\GAZP_m5.csv",
    "$History\indicators\GAZP_m5_indicators.csv"
)
foreach ($Path in $Required) {
    if (!(Test-Path $Path)) { throw "Required file missing: $Path" }
}

$SessionOut = "$History\coverage_audit_v01\session_aware_v021"
$IndicatorOut = "$History\coverage_audit_v01\session_indicators_v021"
if (Test-Path $SessionOut) { throw "Session-Aware output already exists; refusing overwrite: $SessionOut" }
if (Test-Path $IndicatorOut) { throw "Session indicator output already exists; refusing overwrite: $IndicatorOut" }

Write-Host "`n========== 1. HISTORY INDEPENDENT QUALITY ==========" -ForegroundColor Cyan
python "$PythonDir\alpha_moex_multistock_history_v01_quality.py" $DateKey GAZP
if ($LASTEXITCODE -ne 0) { throw "History quality audit failed. Stop here." }

Write-Host "`n========== 2. SESSION-AWARE CALENDAR SELF-TEST ==========" -ForegroundColor Cyan
python "$PythonDir\alpha_moex_session_aware_v021.py" --self-test
if ($LASTEXITCODE -ne 0) { throw "Session-Aware self-test failed. Stop here." }

Write-Host "`n========== 3. SESSION-AWARE OVERLAY ==========" -ForegroundColor Cyan
python "$PythonDir\alpha_moex_session_aware_v021.py" --date-key $DateKey --symbols GAZP
if ($LASTEXITCODE -ne 0) { throw "Session-Aware overlay failed. Stop here." }

Write-Host "`n========== 4. SESSION INDICATOR PERMISSION PATCH SELF-TEST ==========" -ForegroundColor Cyan
python "$PythonDir\alpha_moex_session_indicators_v021_quality.py" --self-test
if ($LASTEXITCODE -ne 0) { throw "Session-indicator v0.2.1 self-test failed. Stop here." }

Write-Host "`n========== 5. SESSION-AWARE INDICATORS ==========" -ForegroundColor Cyan
python "$PythonDir\alpha_moex_session_indicators_v021.py" --date-key $DateKey --symbols GAZP
if ($LASTEXITCODE -ne 0) { throw "Session-aware indicators failed. Stop here." }

Write-Host "`n========== 6. INDEPENDENT INDICATOR QUALITY ==========" -ForegroundColor Cyan
python "$PythonDir\alpha_moex_session_indicators_v021_quality.py" --date-key $DateKey --symbols GAZP
if ($LASTEXITCODE -ne 0) { throw "Session-aware indicator quality audit failed." }

Write-Host "`nALL GAZP DATA GATES PASSED. Scanner still not enabled; this is data validation only." -ForegroundColor Green

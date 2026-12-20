$ErrorActionPreference = "Stop"
$ProjectRoot = "C:\New\TradingRobot"
$PackageRoot = $PSScriptRoot
$PythonDir = Join-Path $PackageRoot "Python"
$Main = Join-Path $PythonDir "alpha_core39_indicators_engine_v08.py"
$QA = Join-Path $PythonDir "alpha_core39_indicators_engine_v08_quality.py"

Write-Host "`n========== CORE39 INDICATORS ENGINE V0.8 SELF-TEST ==========" -ForegroundColor Cyan
& py -3.15 $Main --self-test
$Code = $LASTEXITCODE
if ($Code -ne 0) {
    Write-Host "Main self-test failed: exit $Code" -ForegroundColor Red
    exit 11
}

Write-Host "`n========== CORE39 INDICATORS ENGINE V0.8 RUN ==========" -ForegroundColor Cyan
& py -3.15 $Main --root $ProjectRoot
$Code = $LASTEXITCODE
if ($Code -ne 0) {
    Write-Host "Main engine failed: exit $Code" -ForegroundColor Red
    exit 12
}

Write-Host "`n========== INDEPENDENT QA SELF-TEST ==========" -ForegroundColor Cyan
& py -3.15 $QA --self-test
$Code = $LASTEXITCODE
if ($Code -ne 0) {
    Write-Host "Independent QA self-test failed: exit $Code" -ForegroundColor Red
    exit 13
}

Write-Host "`n========== INDEPENDENT OUTPUT QA ==========" -ForegroundColor Cyan
& py -3.15 $QA --root $ProjectRoot
$Code = $LASTEXITCODE
if ($Code -ne 0) {
    Write-Host "Independent output QA failed: exit $Code" -ForegroundColor Red
    exit 14
}

Write-Host "`nALL CORE39 INDICATORS V0.8 STAGES COMPLETED SUCCESSFULLY" -ForegroundColor Green
exit 0

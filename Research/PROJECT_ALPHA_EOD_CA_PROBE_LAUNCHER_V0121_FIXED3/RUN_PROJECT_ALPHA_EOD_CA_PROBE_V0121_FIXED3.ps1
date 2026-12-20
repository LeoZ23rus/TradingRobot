$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$package = Join-Path $here 'PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0121'
$runner = Join-Path $here 'run_eod_ca_probe_capture_v0121.py'
$inputFile = 'C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv'
$outputDir = 'C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0121_capturefix3'
$python = (Get-Command python -ErrorAction Stop).Source

foreach ($p in @($package, $runner, $inputFile)) {
    if (-not (Test-Path -LiteralPath $p)) { throw "Required path not found: $p" }
}

& $python $runner --package $package --input $inputFile --output $outputDir --timeout 12
$rc = $LASTEXITCODE
if ($rc -ne 0) {
    Write-Host "Runner finished with exit code $rc. Review files in $outputDir" -ForegroundColor Yellow
    exit $rc
}

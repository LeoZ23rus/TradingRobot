$ErrorActionPreference = 'Stop'

# PROJECT ALPHA — CORE 39 history build
# Uses the existing GAZP page cache and downloads the remaining CORE symbols.
# The GAZP per-symbol files are rebuilt from its validated local page cache;
# no repeat MOEX download is expected for GAZP.

$Root = 'C:\New\TradingRobot'
$Data = Join-Path $Root 'TradingRobotData'
$PythonDir = Join-Path $Root 'Python'
$DateKey = '20260825_20261122'
$DateFrom = '2026-08-25'
$DateTill = '2026-11-22'
$History = Join-Path $Data "alpha_multistock_history_v01\$DateKey"
$RankOut = Join-Path $Data 'alpha_moex_universe_rank_v03_20261123'
$Watchlist = Join-Path $RankOut 'alpha_moex_signal_scan_watchlist_v03.csv'
$HistoryScript = Join-Path $PythonDir 'alpha_moex_multistock_history_v01.py'
$QualityScript = Join-Path $PythonDir 'alpha_moex_multistock_history_v01_quality.py'

function Stop-WithMessage([string]$Message) {
    Write-Host "ERROR: $Message" -ForegroundColor Red
    throw $Message
}

Write-Host "`n========== CORE 39 PREFLIGHT ==========" -ForegroundColor Cyan

foreach ($RequiredPath in @($Watchlist, $HistoryScript, $QualityScript)) {
    if (!(Test-Path -LiteralPath $RequiredPath)) {
        Stop-WithMessage "Required file not found: $RequiredPath"
    }
}
if (!(Test-Path -LiteralPath $History)) {
    Stop-WithMessage "GAZP pilot dataset not found: $History"
}

$CoreRows = @(Import-Csv -LiteralPath $Watchlist -Delimiter ';' | Where-Object {
    $_.universe_tier -eq 'CORE_LIQUIDITY'
})
$Symbols = @($CoreRows | Select-Object -ExpandProperty secid -Unique)
if ($Symbols.Count -ne 39) {
    Stop-WithMessage "Expected 39 unique CORE symbols; found $($Symbols.Count). Do not hard-code or guess the missing symbols."
}
if ($Symbols -notcontains 'GAZP') {
    Stop-WithMessage 'GAZP must remain in the 39-symbol batch so aggregate outputs contain the complete CORE universe.'
}

$GazpPagesDir = Join-Path $History 'raw_m1_pages\GAZP'
if (!(Test-Path -LiteralPath $GazpPagesDir)) {
    Stop-WithMessage "GAZP page-cache folder is missing: $GazpPagesDir"
}
$GazpPageCount = @(Get-ChildItem -LiteralPath $GazpPagesDir -Filter 'page_*.json' -File).Count
if ($GazpPageCount -ne 152) {
    Stop-WithMessage "Expected 152 completed GAZP page checkpoints; found $GazpPageCount. Preserve the folder and inspect before continuing."
}
foreach ($GazpFile in @(
    (Join-Path $History 'raw_m1\GAZP_m1.csv'),
    (Join-Path $History 'm5\GAZP_m5.csv'),
    (Join-Path $History 'indicators\GAZP_m5_indicators.csv')
)) {
    if (!(Test-Path -LiteralPath $GazpFile)) {
        Stop-WithMessage "Validated GAZP pilot file is missing: $GazpFile"
    }
}

Write-Host "CORE symbols: $($Symbols.Count)" -ForegroundColor Green
Write-Host "Symbols: $($Symbols -join ', ')"
Write-Host "GAZP cached pages: $GazpPageCount (expected complete checkpoint; reused locally)" -ForegroundColor Green
Write-Host "Date range: $DateFrom — $DateTill"
Write-Host 'The batch includes GAZP so that combined M5/indicator files and metadata describe all 39 symbols.'
Write-Host 'The engine will reuse completed GAZP pages and fetch the other symbols with checkpoint/resume.'

$LogDir = Join-Path $History 'logs'
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
$Stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$BackupDir = Join-Path $Root "_backup_core39_history_$Stamp"
$GazpBackupDir = Join-Path $BackupDir 'GAZP_pilot_source_files'
New-Item -ItemType Directory -Path $GazpBackupDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $History 'raw_m1\GAZP_m1.csv') -Destination $GazpBackupDir -Force
Copy-Item -LiteralPath (Join-Path $History 'm5\GAZP_m5.csv') -Destination $GazpBackupDir -Force
Copy-Item -LiteralPath (Join-Path $History 'indicators\GAZP_m5_indicators.csv') -Destination $GazpBackupDir -Force
Write-Host "GAZP pilot CSV backup: $GazpBackupDir" -ForegroundColor Yellow

$EngineLog = Join-Path $LogDir "core39_history_$Stamp.log"
$QualityLog = Join-Path $LogDir "core39_history_quality_$Stamp.log"

Write-Host "`n========== 1. DOWNLOAD / RESUME CORE 39 ==========" -ForegroundColor Cyan
Write-Host "Full engine log: $EngineLog"
$EngineArgs = @($HistoryScript, '--run', '--symbols') + $Symbols + @(
    '--board', 'TQBR',
    '--date-from', $DateFrom,
    '--date-till', $DateTill,
    '--request-delay', '0.5'
)

& python @EngineArgs 2>&1 | Tee-Object -FilePath $EngineLog | Where-Object {
    $_.ToString() -match 'PROCESSING |checkpoint already complete|resume start=|: M1=|MULTI-STOCK HISTORY PIPELINE COMPLETED|Total M1:|Total M5:|Complete M5:|FATAL ERROR|request retry'
}
$EngineExit = $LASTEXITCODE
if ($EngineExit -ne 0) {
    Write-Host "`nHistory engine failed. Last log lines:" -ForegroundColor Red
    Get-Content -LiteralPath $EngineLog -Tail 100
    Stop-WithMessage "History engine exit code: $EngineExit. Completed page checkpoints are retained; rerun this same script to resume."
}

$MetaPath = Join-Path $History 'alpha_multistock_history_v01_meta.json'
if (!(Test-Path -LiteralPath $MetaPath)) {
    Stop-WithMessage "History metadata was not produced: $MetaPath"
}
$Meta = Get-Content -LiteralPath $MetaPath -Raw | ConvertFrom-Json
if (@($Meta.symbols).Count -ne 39) {
    Stop-WithMessage "History metadata contains $(@($Meta.symbols).Count) symbols instead of 39."
}
$MissingInMeta = @($Symbols | Where-Object { $Meta.symbols -notcontains $_ })
if ($MissingInMeta.Count -gt 0) {
    Stop-WithMessage "Symbols missing from history metadata: $($MissingInMeta -join ', ')"
}

Write-Host "`n========== 2. INDEPENDENT HISTORY QUALITY — CORE 39 ==========" -ForegroundColor Cyan
Write-Host "Full QA log: $QualityLog"
$QualityArgs = @($QualityScript, $DateKey) + $Symbols
& python @QualityArgs 2>&1 | Tee-Object -FilePath $QualityLog | Where-Object {
    $_.ToString() -match '^[A-Z0-9_]+: (PASS|FAIL)|Symbols passed:|Errors:|Total M1:|Total M5:|Total complete M5:|Total incomplete M5:|STATUS:'
}
$QualityExit = $LASTEXITCODE
if ($QualityExit -ne 0) {
    Write-Host "`nHistory quality failed. Last log lines:" -ForegroundColor Red
    Get-Content -LiteralPath $QualityLog -Tail 100
    Stop-WithMessage "Independent history quality exit code: $QualityExit. Do not run Coverage/Session-Aware yet."
}

Write-Host "`n========== CORE 39 HISTORY GATE PASSED ==========" -ForegroundColor Green
Write-Host "Symbols: $(@($Meta.symbols).Count)"
Write-Host "Total M1: $($Meta.total_m1_rows)"
Write-Host "Total M5: $($Meta.total_m5_rows)"
Write-Host "Complete M5: $($Meta.total_m5_complete)"
Write-Host "Incomplete M5: $($Meta.total_m5_incomplete)"
Write-Host "Engine log: $EngineLog"
Write-Host "Quality log: $QualityLog"
Write-Host 'Next required stages: Coverage Audit (39) -> Session-Aware v0.2.1 (39) -> Session Indicators v0.2.1 (39) -> independent QA (39).'
Write-Host 'No QUIK connection and no orders were sent.'

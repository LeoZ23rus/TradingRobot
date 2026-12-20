param(
    [string]$InputCsv = (Join-Path $PSScriptRoot '..\..\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv'),
    [string]$OutputRoot = (Join-Path $PSScriptRoot '..\..\TradingRobotData\daily_portfolio_v0134')
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $InputCsv -PathType Leaf)) { throw "Missing D1 data file $InputCsv" }
$RunDir = Join-Path $OutputRoot (Get-Date -Format 'yyyyMMdd_HHmmss')
python -m unittest discover -s $PSScriptRoot -p 'test_portfolio.py'
if ($LASTEXITCODE -ne 0) { throw 'Portfolio tests failed' }
python (Join-Path $PSScriptRoot 'lab.py') --input $InputCsv --output $RunDir
if ($LASTEXITCODE -ne 0) { throw 'Portfolio research run failed' }
python (Join-Path $PSScriptRoot 'reconcile.py') --input $InputCsv --output $RunDir
if ($LASTEXITCODE -ne 0) { throw 'Ledger reconciliation failed' }
Write-Host "Research only. Results in $RunDir"

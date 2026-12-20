$ErrorActionPreference = "Stop"
$Package = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $Package
$Python = "py"
Write-Host "=============================================================="
Write-Host "PROJECT ALPHA — NEWS ENGINE v0.6.0"
Write-Host "Project root: $ProjectRoot"
Write-Host "=============================================================="
& $Python -3.15 "$Package\Python\alpha_news_entity_resolution_v06.py" --self-test
if ($LASTEXITCODE -ne 0) { throw "News Engine v0.6 self-test failed with exit code $LASTEXITCODE" }
& $Python -3.15 "$Package\Python\alpha_news_entity_resolution_v06.py" --project-root "$ProjectRoot"
if ($LASTEXITCODE -ne 0) { throw "News Engine v0.6 failed with exit code $LASTEXITCODE" }
& $Python -3.15 "$Package\Python\alpha_news_entity_resolution_v06_quality.py" --project-root "$ProjectRoot"
if ($LASTEXITCODE -ne 0) { throw "News Engine v0.6 QA failed with exit code $LASTEXITCODE" }
Write-Host "NEWS ENGINE v0.6 AND INDEPENDENT QA COMPLETED."

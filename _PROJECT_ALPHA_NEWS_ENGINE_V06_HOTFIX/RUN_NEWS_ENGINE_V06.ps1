$ErrorActionPreference = 'Stop'
$Package = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $Package
$Python = 'py'
Write-Output '=============================================================='
Write-Output 'PROJECT ALPHA - NEWS ENGINE v0.6.0'
Write-Output ("Project root: {0}" -f $ProjectRoot)
Write-Output '=============================================================='

& $Python -3.15 (Join-Path $Package 'Python\alpha_news_entity_resolution_v06.py') --self-test
if ($LASTEXITCODE -ne 0) { throw ("News Engine v0.6 self-test failed with exit code {0}" -f $LASTEXITCODE) }

& $Python -3.15 (Join-Path $Package 'Python\alpha_news_entity_resolution_v06.py') --project-root $ProjectRoot
if ($LASTEXITCODE -ne 0) { throw ("News Engine v0.6 failed with exit code {0}" -f $LASTEXITCODE) }

& $Python -3.15 (Join-Path $Package 'Python\alpha_news_entity_resolution_v06_quality.py') --project-root $ProjectRoot
if ($LASTEXITCODE -ne 0) { throw ("News Engine v0.6 QA failed with exit code {0}" -f $LASTEXITCODE) }

Write-Output 'NEWS ENGINE v0.6 AND INDEPENDENT QA COMPLETED.'

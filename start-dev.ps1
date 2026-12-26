<#
.SYNOPSIS
  Starts Docket API, Keeper staging server, and keeper-web in separate PowerShell windows.
.DESCRIPTION
  Goal Line 1 local launcher. Press Ctrl+C in each window (or close the windows) to stop.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot

$DocketDir = Join-Path $RepoRoot "src\docket-azure\src\Docket.Api"
$KeeperDir = Join-Path $RepoRoot "src\keeper-portable"
$WebDir    = Join-Path $RepoRoot "src\keeper-web\server"

$KeeperPy = Join-Path $KeeperDir ".venv\Scripts\python.exe"
$WebPy    = Join-Path $WebDir ".venv\Scripts\python.exe"

if (-not (Test-Path $KeeperPy)) { throw "Missing Keeper venv: $KeeperPy" }
if (-not (Test-Path $WebPy))    { throw "Missing keeper-web venv: $WebPy" }

if (-not (Test-Path (Join-Path $KeeperDir ".env"))) {
    throw "Missing $KeeperDir\.env — copy env.template to .env and fill in ANTHROPIC_API_KEY."
}
if (-not (Test-Path (Join-Path $WebDir ".env"))) {
    throw "Missing $WebDir\.env — copy env.template to .env."
}

Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Docket API (:57526)'; Set-Location '$DocketDir'; `$env:ASPNETCORE_ENVIRONMENT='Development'; dotnet run --no-launch-profile --urls 'https://localhost:57526;http://localhost:57527'"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Keeper (:3000)'; Set-Location '$KeeperDir'; & '$KeeperPy' run.py"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='keeper-web (:3001)'; Set-Location '$WebDir'; & '$WebPy' app.py"

Write-Host ""
Write-Host "Started all three services:"
Write-Host "  Docket API : https://localhost:57526/scalar/v1  (health: /health)"
Write-Host "  Keeper     : http://localhost:3000/health"
Write-Host "  keeper-web : http://localhost:3001/app/attention"
Write-Host "  Review UI  : http://localhost:3001/app/review"
Write-Host ""

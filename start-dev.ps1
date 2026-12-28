<#
.SYNOPSIS
  Starts Docket API, Keeper (portable or azure), and keeper-web in separate PowerShell windows.
.DESCRIPTION
  Local launcher supporting both Goal Line 1 (-KeeperStack portable) and Goal Line 2 (-KeeperStack azure).
  Press Ctrl+C in each window (or close the windows) to stop.
.PARAMETER KeeperStack
  Which Keeper backend to launch: 'portable' (Python/Flask on :3000) or 'azure' (.NET 10 on :3002).
  keeper-web automatically points KEEPER_BASE_URL at the selected stack with zero UI changes.
#>
param(
    [ValidateSet("portable", "azure")]
    [string]$KeeperStack = "portable"
)

$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot

$DocketDir      = Join-Path $RepoRoot "src\docket-azure\src\Docket.Api"
$KeeperPortDir  = Join-Path $RepoRoot "src\keeper-portable"
$KeeperAzureDir = Join-Path $RepoRoot "src\stack-azure\src\Keeper.Api"
$WebDir         = Join-Path $RepoRoot "src\keeper-web\server"

$WebPy = Join-Path $WebDir ".venv\Scripts\python.exe"
if (-not (Test-Path $WebPy)) { throw "Missing keeper-web venv: $WebPy" }
if (-not (Test-Path (Join-Path $WebDir ".env"))) {
    throw "Missing $WebDir\.env — copy env.template to .env."
}

if ($KeeperStack -eq "portable") {
    $KeeperPy = Join-Path $KeeperPortDir ".venv\Scripts\python.exe"
    if (-not (Test-Path $KeeperPy)) { throw "Missing Keeper venv: $KeeperPy" }
    if (-not (Test-Path (Join-Path $KeeperPortDir ".env"))) {
        throw "Missing $KeeperPortDir\.env — copy env.template to .env and fill in ANTHROPIC_API_KEY."
    }
    $KeeperUrl = "http://localhost:3000"
} else {
    $KeeperUrl = "http://localhost:3002"
}

Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Docket API (:57526)'; Set-Location '$DocketDir'; `$env:ASPNETCORE_ENVIRONMENT='Development'; dotnet run --no-launch-profile --urls 'https://localhost:57526;http://localhost:57527'"

if ($KeeperStack -eq "portable") {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Keeper Portable (:3000)'; Set-Location '$KeeperPortDir'; & '$KeeperPy' run.py"
} else {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Keeper Azure (:3002)'; Set-Location '$KeeperAzureDir'; `$env:ASPNETCORE_ENVIRONMENT='Development'; dotnet run --no-launch-profile --urls 'http://localhost:3002'"
}

Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='keeper-web (:3001 -> $KeeperStack)'; Set-Location '$WebDir'; `$env:KEEPER_BASE_URL='$KeeperUrl'; & '$WebPy' app.py"

Write-Host ""
Write-Host "Started all three services (Keeper stack: $KeeperStack):"
Write-Host "  Docket API : https://localhost:57526/scalar/v1  (health: /health)"
Write-Host "  Keeper     : $KeeperUrl/health"
if ($KeeperStack -eq "azure") {
    Write-Host "  Keeper Docs: $KeeperUrl/scalar/v1  (Teams webhook: POST /api/messages)"
}
Write-Host "  keeper-web : http://127.0.0.1:3001/app/attention"
Write-Host "  Review UI  : http://127.0.0.1:3001/app/review"
Write-Host ""

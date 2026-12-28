<#
.SYNOPSIS
  Starts Docket (azure or portable), Keeper (portable or azure), and keeper-web in separate PowerShell windows.
.DESCRIPTION
  Local launcher supporting all 4 cells of the 2x2 two-stack matrix (ADR-001):
    -DocketStack azure|portable  (default: azure)
    -KeeperStack portable|azure  (default: portable)
  Press Ctrl+C in each window (or close the windows) to stop.
#>
param(
    [ValidateSet("azure", "portable")]
    [string]$DocketStack = "azure",
    [ValidateSet("portable", "azure")]
    [string]$KeeperStack = "portable"
)

$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot

$DocketAzureDir = Join-Path $RepoRoot "src\docket-azure\src\Docket.Api"
$DocketPortDir  = Join-Path $RepoRoot "src\docket-portable"
$KeeperPortDir  = Join-Path $RepoRoot "src\keeper-portable"
$KeeperAzureDir = Join-Path $RepoRoot "src\stack-azure\src\Keeper.Api"
$WebDir         = Join-Path $RepoRoot "src\keeper-web\server"

$WebPy = Join-Path $WebDir ".venv\Scripts\python.exe"
if (-not (Test-Path $WebPy)) { throw "Missing keeper-web venv: $WebPy" }
if (-not (Test-Path (Join-Path $WebDir ".env"))) {
    throw "Missing $WebDir\.env — copy env.template to .env."
}

if ($DocketStack -eq "azure") {
    $DocketUrl = "https://localhost:57526"
    $DocketDocs = "https://localhost:57526/scalar/v1"
} else {
    $DocketPy = Join-Path $DocketPortDir ".venv\Scripts\python.exe"
    if (-not (Test-Path $DocketPy)) { throw "Missing Docket Portable venv: $DocketPy" }
    $DocketUrl = "http://localhost:57528"
    $DocketDocs = "http://localhost:57528/docs"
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

if ($DocketStack -eq "azure") {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Docket Azure (:57526)'; Set-Location '$DocketAzureDir'; `$env:ASPNETCORE_ENVIRONMENT='Development'; dotnet run --no-launch-profile --urls 'https://localhost:57526;http://localhost:57527'"
} else {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Docket Portable (:57528)'; Set-Location '$DocketPortDir'; `$env:PORT='57528'; & '$DocketPy' run.py"
}

if ($KeeperStack -eq "portable") {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Keeper Portable (:3000 -> $DocketStack)'; Set-Location '$KeeperPortDir'; `$env:DOCKET_BASE_URL='$DocketUrl'; & '$KeeperPy' run.py"
} else {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='Keeper Azure (:3002 -> $DocketStack)'; Set-Location '$KeeperAzureDir'; `$env:ASPNETCORE_ENVIRONMENT='Development'; `$env:DOCKET_BASE_URL='$DocketUrl'; dotnet run --no-launch-profile --urls 'http://localhost:3002'"
}

Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle='keeper-web (:3001 -> $KeeperStack / $DocketStack)'; Set-Location '$WebDir'; `$env:DOCKET_BASE_URL='$DocketUrl'; `$env:KEEPER_BASE_URL='$KeeperUrl'; & '$WebPy' app.py"

Write-Host ""
Write-Host "Started all three services (Docket: $DocketStack | Keeper: $KeeperStack):"
Write-Host "  Docket API : $DocketDocs  (health: $DocketUrl/health)"
Write-Host "  Keeper     : $KeeperUrl/health"
if ($KeeperStack -eq "azure") {
    Write-Host "  Keeper Docs: $KeeperUrl/scalar/v1  (Teams webhook: POST /api/messages)"
}
Write-Host "  keeper-web : http://127.0.0.1:3001/app/attention"
Write-Host "  Review UI  : http://127.0.0.1:3001/app/review"
Write-Host ""

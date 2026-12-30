<#
.SYNOPSIS
  Runs @kubstack/appwalk against local keeper-web with pre-flight checks and optional SQLite DB backup.
.EXAMPLE
  .\run-keeper-appwalk.ps1 -Suite smoke
  .\run-keeper-appwalk.ps1 -Suite qa -AllowDestructive -BackupDb
  .\run-keeper-appwalk.ps1 -Persona theo -MaxSteps 20 -AllowDestructive
#>
param(
    [ValidateSet("smoke", "qa", "reliability")]
    [string]$Suite = "smoke",
    [string]$Url = "http://127.0.0.1:3001/app/attention",
    [ValidateSet("anthropic", "openai", "gemini", "ollama", "grok")]
    [string]$Provider = "anthropic",
    [string]$Model = "claude-sonnet-4-6",
    [string]$Persona = "",
    [int]$MaxSteps = 20,
    [switch]$AllowDestructive,
    [switch]$BackupDb,
    [int]$ResponseVariantMax = 0,
    [string]$OutputRoot = "C:\Projects\4Minitiz\appwalk-trial\appwalk-output"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")

# 1. Pre-flight health check on keeper-web (and via it, Docket + Keeper)
Write-Host "Checking local keeper-web at $Url ..."
$baseUri = ([System.Uri]$Url).GetLeftPart([System.UriPartial]::Authority)
try {
    $health = Invoke-RestMethod -Uri "$baseUri/health" -TimeoutSec 5
    Write-Host "  keeper-web : OK ($($health.docket) | $($health.keeper))"
} catch {
    throw "keeper-web is not reachable at $baseUri/health. Start services first with .\start-dev.ps1."
}

try {
    $users = Invoke-RestMethod -Uri "$baseUri/api/users" -TimeoutSec 5
    Write-Host "  Docket API : OK ($($users.Count) user(s))"
} catch {
    throw "Docket API is unreachable via $baseUri/api/users (503). Check the Docket window (and clear ConnectionStrings__DefaultConnection if using SQLite dev)."
}

try {
    $null = Invoke-RestMethod -Uri "$baseUri/keeper/proposals?status=pending_review" -TimeoutSec 5
    Write-Host "  Keeper API : OK"
} catch {
    throw "Keeper API is unreachable via $baseUri/keeper/proposals. Check the Keeper window."
}

# 2. Optional SQLite DB backup
if ($BackupDb) {
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $backupDir = Join-Path (Split-Path $OutputRoot -Parent) "db-backups\$stamp"
    New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
    $dbs = @(
        (Join-Path $RepoRoot "src\docket-azure\src\Docket.Api\docket-dev.db"),
        (Join-Path $RepoRoot "src\docket-portable\docket-portable-dev.db"),
        (Join-Path $RepoRoot "src\keeper-portable\keeper-staging.db")
    )
    foreach ($db in $dbs) {
        if (Test-Path $db) {
            Copy-Item $db -Destination $backupDir -Force
            Write-Host "  Backed up  : $(Split-Path $db -Leaf) -> $backupDir"
        }
    }
}

# 3. Load ANTHROPIC_API_KEY from keeper-portable\.env if provider=anthropic and key not set
if ($Provider -eq "anthropic" -and -not $env:ANTHROPIC_API_KEY) {
    $envFile = Join-Path $RepoRoot "src\keeper-portable\.env"
    if (Test-Path $envFile) {
        $match = Get-Content $envFile | Select-String '^ANTHROPIC_API_KEY='
        if ($match) {
            $env:ANTHROPIC_API_KEY = ($match.Line -replace '^ANTHROPIC_API_KEY=', '').Trim().Trim('"').Trim("'")
            Write-Host "  API key    : loaded ANTHROPIC_API_KEY from src\keeper-portable\.env"
        }
    }
}

New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null

# 4. Run Appwalk
if ($Persona) {
    $argsList = @(
        "-y", "@kubstack/appwalk", "run", $Url,
        "--provider", $Provider,
        "--model", $Model,
        "--persona", $Persona,
        "--max-steps", "$MaxSteps",
        "--output", $OutputRoot
    )
    if ($AllowDestructive) { $argsList += "--allow-destructive" }
    if ($ResponseVariantMax -gt 0) { $argsList += @("--response-variant-max", "$ResponseVariantMax") }
    Write-Host "`nRunning Appwalk persona '$Persona'..."
    & npx @argsList
    exit $LASTEXITCODE
}

if ($Suite -eq "smoke") {
    $argsList = @(
        "-y", "@kubstack/appwalk", "run", $Url,
        "--provider", $Provider,
        "--model", $Model,
        "--persona", "noah",
        "--max-steps", "$MaxSteps",
        "--output", $OutputRoot,
        "--scope", "Explore What's New, Series, Minutes, and Item history. Do not submit transcripts on Review Proposals."
    )
    if ($AllowDestructive) { $argsList += "--allow-destructive" }
    if ($ResponseVariantMax -gt 0) { $argsList += @("--response-variant-max", "$ResponseVariantMax") }
    Write-Host "`nRunning Appwalk smoke suite (noah)..."
    & npx @argsList
    exit $LASTEXITCODE
}

# Multi-persona YAML suite (qa or reliability)
$tmpConfig = Join-Path $OutputRoot "run-config-$(Get-Date -Format 'yyyyMMdd-HHmmss').yaml"
$allowDestructiveYaml = if ($AllowDestructive) { "true" } else { "false" }

if ($Suite -eq "qa") {
    $runsBlock = @"
  - name: Newcomer core flow
    persona: noah
    scope: Browse What's New, open Series, open a meeting, add an item prefixed with AW, add a note, and set a reminder.
  - name: Counts and status math
    persona: audrey
    scope: Verify counts across What's New, Series, and Minutes after adding, completing, and deferring items prefixed with AW.
  - name: Dates and reminders across timezones
    persona: theo
    scope: Check due-date labels across What's New, Minutes, and Item pages, and test creating and snoozing reminders (+1d, +3d).
  - name: State propagation
    persona: tara
    scope: Update items, finalize a meeting, carry forward open items into a next meeting, and check downstream updates.
  - name: Mobile and touch layout
    persona: mia
    scope: Check layout fit and button reachability on What's New, Series, Minutes, and Item pages on phone and tablet viewports.
  - name: Keyboard accessibility
    persona: kai
    scope: Navigate What's New, Series, Minutes, and Item pages using only Tab, Enter, and Escape.
  - name: Bad inputs and rapid clicks
    persona: freddie
    scope: Test invalid date formats, past reminder dates, HTML in text fields, and double-clicking Add note.
"@
} else {
    $runsBlock = @"
  - name: Rapid double-clicks
    persona: riley
    scope: Rapidly click Add note, Save reminder, Mark caught up, and Watch toggles to check for duplicates or stuck states.
  - name: Backtracking and reloads
    persona: blake
    scope: Navigate across What's New, Series, Minutes, and Item with back/forward and reloads mid-flow.
  - name: Network failure recovery
    persona: gabe
    scope: Verify error banners and recovery when API requests fail or time out.
  - name: Hoverless touch controls
    persona: hana
    scope: Check whether row actions and menus work without hovering.
"@
}

$yaml = @"
version: 1
url: $Url
provider: $Provider
model: $Model
output: $($OutputRoot -replace '\\','/')
maxSteps: $MaxSteps
safety:
  allowDestructive: $allowDestructiveYaml
  block:
    - $baseUri/keeper/proposals
runs:
$runsBlock
"@

Set-Content -Path $tmpConfig -Value $yaml -Encoding UTF8
Write-Host "`nRunning Appwalk '$Suite' suite (config: $tmpConfig)..."
$argsList = @("-y", "@kubstack/appwalk", "run", "--config", $tmpConfig)
if ($ResponseVariantMax -gt 0) { $argsList += @("--response-variant-max", "$ResponseVariantMax") }
& npx @argsList
exit $LASTEXITCODE

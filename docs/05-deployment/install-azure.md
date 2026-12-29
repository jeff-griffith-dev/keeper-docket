# Installing Keeper / Docket on Microsoft Azure

This guide walks through a complete, end-to-end installation of the **Azure Stack** (`docket-azure` .NET 9 + `stack-azure` .NET 10 + `keeper-web`) on **Azure Container Apps**, **Azure Container Registry (ACR)**, **Azure SQL Database**, and **Azure AI Foundry** (per [ADR-001](../02-architecture/ADR-001-two-stack.md) and [ADR-004](../02-architecture/ADR-004-ai-orchestration.md)).

It is written for running a real test installation from scratch and tearing it down cleanly afterward.

---

## Architecture Deployed

```
Internet (HTTPS)
   │
   ▼
[ keeper-web ]  (Azure Container App — external HTTPS :3001)
   ├──► [ docket-azure ]  (Azure Container App — internal HTTP :8080) ──► Azure SQL Database
   └──► [ keeper-azure ]  (Azure Container App — internal/external :3002) ──► Azure AI Foundry (gpt-4o)
                ▲                                                      └──► SQLite staging (/data)
                │ (optional)
         Azure Bot Service / Microsoft Teams (POST /api/messages)
```

---

## Prerequisites

1. **Azure subscription** with permissions to create Resource Groups, ACR, Azure SQL, and Container Apps.
2. **Azure CLI (`az`)** installed and signed in (`az login`).
3. **Azure AI Foundry / Azure OpenAI deployment** already provisioned — have these ready:
   - `AZURE_OPENAI_ENDPOINT` (e.g. `https://<resource>.services.ai.azure.com/openai/v1/` or `https://<resource>.openai.azure.com/`)
   - `AZURE_OPENAI_DEPLOYMENT` (e.g. `gpt-4o`)
   - `AZURE_OPENAI_API_KEY` (or configure Managed Identity after deployment)
4. **This repository** checked out locally (`cd C:\Projects\4Minitiz\Repo`).
5. **`.NET 9 SDK` + `dotnet-ef`** *(only needed in Step 3 to push the EF Core schema to Azure SQL)*:
   ```powershell
   dotnet tool install --global dotnet-ef
   ```

> **No local Docker needed:** Step 2 uses `az acr build` to build all 3 container images remotely inside Azure Container Registry.

---

## Step 1 — Set Variables & Create Resource Group + ACR

> **PowerShell tip:** Run all steps in the **same** PowerShell terminal (or if you save steps into separate `.ps1` files, dot-source them with `. .\step1.ps1` so variables persist across scripts).

Run in **PowerShell** (adjust `$LOCATION` and `$SUFFIX` so names are globally unique):

```powershell
$SUFFIX   = Get-Random -Minimum 1000 -Maximum 9999
$RG       = "rg-keeper-docket-test"
$LOCATION = "eastus2"
$ACR_NAME = "acrkeeperdocket$SUFFIX"
$CAE_NAME = "cae-keeper-docket"
$SQL_SRV  = "sql-keeper-docket-$SUFFIX"
$SQL_DB   = "docket"
$SQL_USER = "docketadmin"
$SQL_PASS = "ChangeMe!StrongP@ss$SUFFIX"   # Must meet Azure SQL complexity rules

# Fill in your Azure AI Foundry / Azure OpenAI details:
$AOAI_ENDPOINT   = "https://<your-resource>.services.ai.azure.com/openai/v1/"
$AOAI_DEPLOYMENT = "gpt-4o"
$AOAI_API_KEY    = "<your-api-key>"

# Create Resource Group and Container Registry
az group create --name $RG --location $LOCATION
az acr create --resource-group $RG --name $ACR_NAME --sku Basic --admin-enabled true

$ACR_LOGIN = az acr show --name $ACR_NAME --query loginServer -o tsv
$ACR_USER  = az acr credential show --name $ACR_NAME --query username -o tsv
$ACR_PASS  = az acr credential show --name $ACR_NAME --query "passwords[0].value" -o tsv
```

---

## Step 2 — Build & Push the 3 Container Images

From the **repository root** (`C:\Projects\4Minitiz\Repo`), build all three images directly in ACR. Building from the repo root is required so `stack-azure` bundles `src/core/prompts/extract_commitments.v1.md`:

```powershell
az acr build --registry $ACR_NAME --image docket-azure:v1 --file src/docket-azure/Dockerfile .
az acr build --registry $ACR_NAME --image keeper-azure:v1 --file src/stack-azure/Dockerfile .
az acr build --registry $ACR_NAME --image keeper-web:v1   --file src/keeper-web/Dockerfile .
```

Verify all 3 repositories exist:

```powershell
az acr repository list --name $ACR_NAME -o table
```

---

## Step 3 — Provision Azure SQL Database & Apply Schema

> **Database mode note:** `docket-azure` uses **Azure SQL** when `ASPNETCORE_ENVIRONMENT` is `Production` or `Staging`, and **SQLite** when `ASPNETCORE_ENVIRONMENT=Development`.
> - **Option A (below — recommended full Azure test):** Uses real **Azure SQL** (`ASPNETCORE_ENVIRONMENT=Production`). Note that `X-Dev-User-Id` header switching is disabled in `Production` by design (all calls act as the seeded `00000000-0000-0000-0000-000000000001` stub user until JWT auth is wired).
> - **Option B (fast dev-switcher test, zero Azure SQL cost):** Skip Step 3 entirely and deploy `docket-azure` with `ASPNETCORE_ENVIRONMENT=Development` (uses SQLite inside the container and enables the topbar `as <User>` switcher + `/scalar/v1`).

### 3.1 Create Azure SQL Server & Database

```powershell
az sql server create `
  --resource-group $RG `
  --name $SQL_SRV `
  --location $LOCATION `
  --admin-user $SQL_USER `
  --admin-password $SQL_PASS

# Allow Azure services (Container Apps) to reach Azure SQL
az sql server firewall-rule create `
  --resource-group $RG `
  --server $SQL_SRV `
  --name AllowAzureServices `
  --start-ip-address 0.0.0.0 `
  --end-ip-address 0.0.0.0

# Allow your current workstation IP temporarily so dotnet-ef can apply migrations
$MY_IP = (Invoke-RestMethod -Uri "https://api.ipify.org").Trim()
az sql server firewall-rule create `
  --resource-group $RG `
  --server $SQL_SRV `
  --name AllowMyWorkstation `
  --start-ip-address $MY_IP `
  --end-ip-address $MY_IP

# Create Basic-tier database (~$5/month, prorated hourly for a test install)
az sql db create `
  --resource-group $RG `
  --server $SQL_SRV `
  --name $SQL_DB `
  --edition Basic `
  --capacity 5

$SQL_CONN = "Server=tcp:$SQL_SRV.database.windows.net,1433;Initial Catalog=$SQL_DB;Persist Security Info=False;User ID=$SQL_USER;Password=$SQL_PASS;MultipleActiveResultSets=False;Encrypt=True;TrustServerCertificate=False;Connection Timeout=30;"
```

### 3.2 Apply EF Core Migrations & Seed Stub User

```powershell
$env:ASPNETCORE_ENVIRONMENT = "Production"
$env:ConnectionStrings__DefaultConnection = $SQL_CONN

Push-Location src\docket-azure
dotnet ef database update --project src\Docket.Infrastructure --startup-project src\Docket.Api
Pop-Location
```

Because `DevSeedAsync` only runs in `Development`, insert the v1 stub user once so `POST /series` and `StubCurrentUserService` have a matching `Users` row in Azure SQL. Run this in the **Azure Portal → SQL Database → Query Editor** (or `sqlcmd`):

```sql
IF NOT EXISTS (SELECT 1 FROM Users WHERE Id = '00000000-0000-0000-0000-000000000001')
BEGIN
    INSERT INTO Users (Id, Email, DisplayName, ExternalId, CreatedAt, UpdatedAt)
    VALUES (
        '00000000-0000-0000-0000-000000000001',
        'dev@docket.local',
        'Dev User (Stub)',
        NULL,
        SYSDATETIMEOFFSET(),
        SYSDATETIMEOFFSET()
    );
END
```

---

## Step 4 — Deploy to Azure Container Apps

### 4.1 Create the Container Apps Environment

```powershell
az containerapp env create `
  --name $CAE_NAME `
  --resource-group $RG `
  --location $LOCATION
```

### 4.2 Deploy `docket-azure` (Internal Ingress on `:8080`)

```powershell
az containerapp create `
  --name docket-azure `
  --resource-group $RG `
  --environment $CAE_NAME `
  --image "$ACR_LOGIN/docket-azure:v1" `
  --registry-server $ACR_LOGIN `
  --registry-username $ACR_USER `
  --registry-password $ACR_PASS `
  --ingress internal `
  --target-port 8080 `
  --min-replicas 1 --max-replicas 2 `
  --secrets "sql-conn=$SQL_CONN" `
  --env-vars `
    ASPNETCORE_ENVIRONMENT=Production `
    ASPNETCORE_URLS=http://+:8080 `
    ConnectionStrings__DefaultConnection=secretref:sql-conn

$DOCKET_FQDN = az containerapp show --name docket-azure --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv
$DOCKET_INTERNAL_URL = "https://$DOCKET_FQDN"
Write-Host "Docket internal URL: $DOCKET_INTERNAL_URL"
```

> **Option B shortcut (SQLite + Dev User Switcher):** Omit `--secrets` and `ConnectionStrings__DefaultConnection`, and set `ASPNETCORE_ENVIRONMENT=Development` instead of `Production`.

### 4.3 Deploy `keeper-azure` & `keeper-web`

First re-query `$DOCKET_INTERNAL_URL` (safe even if you opened a new shell) and create `keeper-azure` (use `--ingress external` if you plan to test Teams `/api/messages` or run `src/core/evals/run_evals.py --target http` from your workstation; otherwise `--ingress internal`):

```powershell
$DOCKET_FQDN         = az containerapp show --name docket-azure --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv
$DOCKET_INTERNAL_URL = "https://$DOCKET_FQDN"

az containerapp create `
  --name keeper-azure `
  --resource-group $RG `
  --environment $CAE_NAME `
  --image "$ACR_LOGIN/keeper-azure:v1" `
  --registry-server $ACR_LOGIN `
  --registry-username $ACR_USER `
  --registry-password $ACR_PASS `
  --ingress external `
  --target-port 3002 `
  --min-replicas 1 --max-replicas 1 `
  --secrets "aoai-key=$AOAI_API_KEY" `
  --env-vars `
    ASPNETCORE_ENVIRONMENT=Development `
    ASPNETCORE_URLS=http://+:3002 `
    DOCKET_BASE_URL=$DOCKET_INTERNAL_URL `
    DOCKET_SSL_VERIFY=true `
    AZURE_OPENAI_ENDPOINT=$AOAI_ENDPOINT `
    AZURE_OPENAI_DEPLOYMENT=$AOAI_DEPLOYMENT `
    AZURE_OPENAI_API_KEY=secretref:aoai-key `
    KEEPER_STAGING_DB=/data/keeper-azure-staging.db `
    AGENTSSDK_ALLOW_ANONYMOUS=true

$KEEPER_FQDN = az containerapp show --name keeper-azure --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv
$KEEPER_URL  = "https://$KEEPER_FQDN"
Write-Host "Keeper Azure URL: $KEEPER_URL"
```

> **Persistence note:** For a quick test install, `/data/keeper-azure-staging.db` lives on container-local storage (persists while the single replica stays warm, resets on revision restart). For durable staging/watches/reminders across restarts, mount an **Azure Files share** to `/data` on `keeper-azure` via `az containerapp env storage set`.

Now deploy `keeper-web` (external HTTPS on `:3001`):

```powershell
az containerapp create `
  --name keeper-web `
  --resource-group $RG `
  --environment $CAE_NAME `
  --image "$ACR_LOGIN/keeper-web:v1" `
  --registry-server $ACR_LOGIN `
  --registry-username $ACR_USER `
  --registry-password $ACR_PASS `
  --ingress external `
  --target-port 3001 `
  --min-replicas 1 --max-replicas 2 `
  --env-vars `
    DOCKET_BASE_URL=$DOCKET_INTERNAL_URL `
    DOCKET_SSL_VERIFY=true `
    KEEPER_BASE_URL=$KEEPER_URL `
    PORT=3001

$WEB_FQDN = az containerapp show --name keeper-web --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv
$WEB_URL  = "https://$WEB_FQDN"
Write-Host "keeper-web URL: $WEB_URL/app/attention"

# Point keeper-azure's review links back to the real keeper-web HTTPS URL
az containerapp update `
  --name keeper-azure `
  --resource-group $RG `
  --set-env-vars "KEEPER_WEB_URL=$WEB_URL"
```

---

## Step 5 — (Optional) Connect Microsoft Teams via Azure Bot Service

1. In the Azure Portal, create an **Azure Bot** resource (Multi-Tenant or Single-Tenant Entra app).
2. Set the **Messaging endpoint** to:
   ```
   https://<KEEPER_FQDN>/api/messages
   ```
3. Enable the **Microsoft Teams** channel under *Channels*.
4. For production auth, remove `AGENTSSDK_ALLOW_ANONYMOUS=true`, set `ASPNETCORE_ENVIRONMENT=Production`, and configure your Entra Bot `Connections` / `TokenValidation` settings on `keeper-azure`.
5. Remember [ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md): Teams is intake & status only — pasting a transcript stages a proposal and replies with a link to `https://<WEB_FQDN>/app/review?id=...`.

---

## Step 6 — Verify the Installation

Run these checks from your workstation:

```powershell
# Re-query URLs so Step 6 works even in a fresh PowerShell window
$WEB_URL    = "https://" + (az containerapp show --name keeper-web   --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv)
$KEEPER_URL = "https://" + (az containerapp show --name keeper-azure --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv)

# 1. Health checks through keeper-web
Invoke-RestMethod "$WEB_URL/health"
Invoke-RestMethod "$WEB_URL/api/health"
Invoke-RestMethod "$WEB_URL/keeper/health"

# 2. Verify seeded system labels & users from Azure SQL
Invoke-RestMethod "$WEB_URL/api/labels"
Invoke-RestMethod "$WEB_URL/api/users"

# 3. Run the shared extraction eval suite directly against your Azure deployment!
python src\core\evals\run_evals.py --target http --url $KEEPER_URL
```

Then open **`$WEB_URL/app/attention`** in your browser:
1. Go to **Series** (`/app/series`) → create a test series → add a participant.
2. Go to **Review** (`/app/review`) → paste `src/core/evals/fixtures/bridge_meeting_1.txt` → click **Extract & Stage** → confirm Azure AI Foundry extracts all 4 items with quotes and flags `Project Manager`.
3. Resolve `Project Manager` → click **Confirm & Write to Docket** → verify Draft Minutes opens and persists in Azure SQL.
4. Return to **What's New** (`/app/attention`) → verify items, Watch, Personal Reminder, and **Mark caught up** work.

---

## Step 7 — Troubleshooting

| Symptom | Likely Cause & Fix |
|---|---|
| `keeper-web` returns `503 DOCKET_UNAVAILABLE` | Verify `DOCKET_BASE_URL` uses `https://<docket-fqdn>` (Azure Container Apps internal ingress terminates HTTPS) and check logs: `az containerapp logs show --name docket-azure --resource-group $RG --tail 50`. |
| `422 EXTRACTION_FAILED` with `DeploymentNotFound` | Check `AZURE_OPENAI_DEPLOYMENT` matches your exact Azure AI Foundry deployment name (not necessarily the base model name). |
| `500` on `POST /series` with FK violation on `CreatedBy` | The v1 stub user row (`00000000-0000-0000-0000-000000000001`) wasn't seeded in Azure SQL (re-run the SQL snippet in Step 3.2). |
| `401 Unauthorized` on `POST /api/messages` | Ensure `AGENTSSDK_ALLOW_ANONYMOUS=true` is set for local Emulator tests, or configure Azure Bot Entra token validation for Teams. |

---

## Step 8 — Clean Teardown

When your test installation is complete, delete the entire Resource Group in one command to stop all billing:

```powershell
az group delete --name $RG --yes --no-wait
```

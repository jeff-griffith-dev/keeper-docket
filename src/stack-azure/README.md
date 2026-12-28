# Keeper — Azure Stack (`src/stack-azure`)

C# / .NET 10 implementation of **Keeper** (Goal Line 2, `INT-003`), built against the exact same contracts, prompts, schemas, and evals as `src/keeper-portable`:

- **AI orchestration (ADR-004):** Microsoft Agent Framework (`Microsoft.Agents.AI` + `Microsoft.Agents.AI.OpenAI`) wrapping `AzureOpenAIClient` → `IChatClient` → `ChatClientAgent`, loading the shared prompt from [src/core/prompts/extract_commitments.v1.md](../core/prompts/extract_commitments.v1.md).
- **Teams / Bot channel intake (ADR-008):** Microsoft 365 Agents SDK (`Microsoft.Agents.Hosting.AspNetCore`) exposing an intake-only `POST /api/messages` endpoint (stages proposals and replies with a `keeper-web` review link; never writes directly to Docket).
- **Full HTTP contract parity (`INT-001` + `INT-002`):** Exposes `/health`, `/proposals*`, `/whats-new*`, `/watches*`, and `/reminders*` so `keeper-web` switches backends via `KEEPER_BASE_URL=http://localhost:3002` with **zero UI code changes**.
- **Persistence:** EF Core + SQLite (`keeper-azure-staging.db`, swappable to Azure SQL via connection string) keeping Docket's schema clean (ADR-002).

## Layout

```
src/stack-azure/
├── Keeper.sln
├── env.template
└── src/
    ├── Keeper.Core/            ← Models, validation, reconciliation, briefing, commit orchestration
    ├── Keeper.Infrastructure/  ← EF Core SQLite store, Agent Framework extractor, typed DocketClient
    ├── Keeper.Api/             ← .NET 10 Minimal API (:3002) + Scalar (/scalar/v1) + Teams /api/messages
    └── Keeper.Tests/           ← xUnit + WebApplicationFactory + SQLite tests
```

## Setup

1. Copy `env.template` to `.env` in `src/stack-azure/` and set your Azure OpenAI / Azure AI Foundry details:
   ```env
   AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
   AZURE_OPENAI_DEPLOYMENT=your-deployment-name
   # Optional: leave blank to authenticate via DefaultAzureCredential (az login / Managed Identity)
   AZURE_OPENAI_API_KEY=...
   DOCKET_BASE_URL=https://localhost:57526
   DOCKET_SSL_VERIFY=false
   ```
2. Run directly (or launch all 3 services via `..\..\start-dev.ps1 -KeeperStack azure`):
   ```powershell
   cd src/stack-azure
   dotnet run --project src/Keeper.Api --no-launch-profile --urls "http://localhost:3002"
   ```
   - Health: `http://localhost:3002/health`
   - Scalar API Explorer (Development): `http://localhost:3002/scalar/v1`
   - Teams / Bot Framework Emulator webhook: `POST http://localhost:3002/api/messages`

## Tests & Shared Evals

```powershell
# Unit & integration tests (no live Azure credentials required)
dotnet test

# Live extraction evals against Azure OpenAI (with Keeper.Api running on :3002)
python ..\core\evals\run_evals.py --target http --url http://localhost:3002
```

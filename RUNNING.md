# Running Keeper / Docket Locally

> **Deploying to the cloud?** See **[docs/05-deployment/](docs/05-deployment/README.md)** for step-by-step **[Azure](docs/05-deployment/install-azure.md)** (Container Apps + Azure SQL + Foundry) and **[AWS](docs/05-deployment/install-aws.md)** (EC2 Docker Compose + RDS PostgreSQL 16) installation instructions.

## Quick Start (one command on Windows)

```powershell
cd C:\Projects\4Minitiz\Repo

# Goal Line 1 — Azure Docket (.NET 9 :57526) + Portable Keeper (Python :3000)
.\start-dev.ps1

# Full Azure Stack — Azure Docket (.NET 9 :57526) + Azure Keeper (.NET 10 :3002)
.\start-dev.ps1 -DocketStack azure -KeeperStack azure

# Full Portable Stack — Portable Docket (Python :57528) + Portable Keeper (Python :3000)
.\start-dev.ps1 -DocketStack portable -KeeperStack portable

# Cross-Stack Mix — Portable Docket (Python :57528) + Azure Keeper (.NET 10 :3002)
.\start-dev.ps1 -DocketStack portable -KeeperStack azure
```

That launches three titled PowerShell windows:

| Service | URL | Purpose |
|---|---|---|
| **Docket (Azure)** | `https://localhost:57526` (Scalar docs: `/scalar/v1`) | .NET 9 commitment store & REST API |
| **Docket (Portable)** | `http://localhost:57528` (Swagger docs: `/docs`) | Python FastAPI + SQLAlchemy (SQLite/PostgreSQL) commitment store |
| **Keeper (Portable)** | `http://localhost:3000` (`/health`) | Python transcript extraction, SQLite staging & Slack intake |
| **Keeper (Azure)** | `http://localhost:3002` (`/health`, `/scalar/v1`, `/api/messages`) | .NET 10 Agent Framework extraction, SQLite staging & Teams intake |
| **keeper-web** | `http://localhost:3001` | Browser UI & Review Console (works with all 4 stack combinations with zero UI edits) |

Start in the browser at **http://127.0.0.1:3001/app/attention** (**What's New** Daily Start) or jump straight to **http://127.0.0.1:3001/app/review** to submit/review a transcript. Use the topbar **`as <User>`** selector to switch between real Docket users in local development (`X-Dev-User-Id`).

---

## First-Time Setup

### 1. Docket API (`src/docket-azure`)
- Requires **.NET 9 SDK** (or newer).
- Dev DB is SQLite (`src/Docket.Api/docket-dev.db`, created & seeded automatically on startup).
- Verify: `dotnet test src\docket-azure\Docket.sln` → **180 passed**.

### 1b. Docket — Portable Stack (`src/docket-portable`)
```powershell
cd src\docket-portable
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```
- Defaults to SQLite (`docket-portable-dev.db`) on `http://localhost:57528` (`/docs` for Swagger UI).
- Optional PostgreSQL 16 via `docker compose up -d` (`DATABASE_URL=postgresql+psycopg://docket:docket@localhost:5433/docket`).
- Verify: `src\docket-portable\.venv\Scripts\pytest.exe src\docket-portable\tests -v` → **12 passed**.

### 2. Keeper (`src/keeper-portable`)
```powershell
cd src\keeper-portable
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy env.template .env
```
Required `.env` keys:
- `ANTHROPIC_API_KEY` — required for extraction
- `KEEPER_MODEL` — defaults to `claude-sonnet-4-6`
- `DOCKET_BASE_URL=https://localhost:57526`
- `DOCKET_SSL_VERIFY=false` *(local dev cert only — set `true` in production)*
- `KEEPER_WEB_URL=http://localhost:3001`
- `KEEPER_STAGING_DB=keeper-staging.db`
- `SLACK_BOT_TOKEN` & `SLACK_SIGNING_SECRET` — optional; leave blank if submitting transcripts only via `keeper-web`

### 2b. Keeper — Azure Stack (`src/stack-azure`)
- Requires **.NET 10 SDK** (for `Microsoft.Agents.AI` `1.29.0`).
- Copy `src\stack-azure\env.template` to `src\stack-azure\.env` and configure:
  - `AZURE_OPENAI_ENDPOINT` — Azure OpenAI / Azure AI Foundry resource endpoint
  - `AZURE_OPENAI_DEPLOYMENT` — deployed model name
  - `AZURE_OPENAI_API_KEY` — optional (omit to use `DefaultAzureCredential` via `az login` / Managed Identity)
  - `DOCKET_BASE_URL=https://localhost:57526`, `DOCKET_SSL_VERIFY=false` *(local dev only)*
- See **[src/stack-azure/README.md](src/stack-azure/README.md)** for full details and local Teams `/api/messages` testing.

### 3. keeper-web (`src/keeper-web/server`)
```powershell
cd src\keeper-web\server
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy env.template .env
```
Required `.env` keys:
- `DOCKET_BASE_URL=https://localhost:57526`
- `DOCKET_SSL_VERIFY=false` *(local dev cert only)*
- `KEEPER_BASE_URL=http://localhost:3000`
- `PORT=3001`

---

## Tests & Evals

```powershell
# Docket — Azure (180 tests)
dotnet test src\docket-azure\Docket.sln --verbosity minimal

# Docket — Portable (12 pytest)
src\docket-portable\.venv\Scripts\pytest.exe src\docket-portable\tests -v

# Keeper — Portable unit tests (18 tests)
src\keeper-portable\.venv\Scripts\python.exe -m unittest discover -s src\keeper-portable\tests -v

# Keeper — Azure unit & integration tests (25 tests)
dotnet test src\stack-azure\Keeper.sln --verbosity minimal

# Shared extraction evals (src/core/evals/run_evals.py)
python src\core\evals\run_evals.py --dry-run
src\keeper-portable\.venv\Scripts\python.exe src\core\evals\run_evals.py --target portable
python src\core\evals\run_evals.py --target http --url http://localhost:3002   # against Azure Keeper
```

---

## Browsing the Docket API (Scalar — the .NET 9 Alternative to Swagger UI)

Docket does **not** use Swashbuckle/Swagger UI. Because it targets **.NET 9**, it uses `Microsoft.AspNetCore.OpenApi` + **Scalar** (`Scalar.AspNetCore`), which provides an interactive API explorer and request runner similar to Swagger UI.

With Docket running in `Development` mode (`.\start-dev.ps1` sets `ASPNETCORE_ENVIRONMENT=Development`):

- **Interactive API explorer (Scalar):** [https://localhost:57526/scalar/v1](https://localhost:57526/scalar/v1) *(HTTP fallback: `http://localhost:57527/scalar/v1`)*
- **Raw OpenAPI JSON:** `https://localhost:57526/openapi/v1.json`
- **Health check:** `https://localhost:57526/health`

> Both `/scalar/v1` and `/openapi/v1.json` are enabled **only** when `ASPNETCORE_ENVIRONMENT=Development`. If your browser warns about the localhost HTTPS certificate, either accept the dev cert warning, run `dotnet dev-certs https --trust`, or use `http://localhost:57527/scalar/v1`.

---

## Slack Integration (`POST /slack/events`)

Slack connects to Keeper via HTTP (`POST /slack/events` on port `3000`, typically exposed locally through `ngrok http 3000`). Full setup, required OAuth scopes, event subscriptions, example payloads, and troubleshooting are documented in **[src/keeper-portable/SLACK.md](src/keeper-portable/SLACK.md)**.

---

## Common Workflow

1. Create or open a series in **Series** (`/app/series`). Ensure people who will own items exist as users and `Invited` participants.
2. Submit a transcript via Slack or **Review Proposals** (`/app/review`). Nothing is written to Docket yet.
3. Review every extracted commitment, evidence quote, due date, and `Adhoc`/`Recurring` type. Assign real Docket users for any flagged roles (e.g. `Project Manager`).
4. Click **Confirm & Write to Docket** → opens **Draft Minutes** (`/app/minutes?id=...`).
5. Click **Finalize**: Docket blocks any unresolved `Adhoc` item (`409 UNRESOLVED_ITEMS`). Mark it **Done**, or **Defer** it (which promotes its topic to `Recurring` so it carries forward automatically to the next meeting).
6. Create the next meeting in `/app/series` and verify carried-forward items link cleanly in **Item History** (`/app/item?id=...`).
7. Start your day in **What's New** (`/app/attention`): switch to your user in the topbar, review *New Since Last Check* (including `assignedInAbsentia` items and new notes), click **✓ Mark caught up**, set personal **🔔 Remind me** dates, or click **☆ Watch** on any item in `/app/minutes` or `/app/item` to follow up on dependencies without cluttering your own list.

---

## Troubleshooting

- **Slow responses on Windows (`~2.5s`):** use `http://127.0.0.1:3001` (and `http://127.0.0.1:3000` for `KEEPER_BASE_URL`) instead of `localhost` to avoid IPv6 `::1` fallback latency (~`0.5s` vs `~2.8s`).
- **HTTPS cert error calling Docket:** ensure `DOCKET_SSL_VERIFY=false` is set in both `src/keeper-portable/.env` and `src/keeper-web/server/.env`.
- **Slack socket/port:** `keeper-web` runs on `3001`, Keeper on `3000`. If Windows denies binding a port transiently, retry once or change `PORT` in `.env` (and update `KEEPER_BASE_URL` / `KEEPER_WEB_URL` to match).
- **Anthropic `404 model not found`:** set `KEEPER_MODEL` in `src/keeper-portable/.env` to an active model (default: `claude-sonnet-4-6`).
- **Pre-creation gate (`409 UNRESOLVED_DRAFTS_EXIST`):** finalize or abandon the existing Draft Minutes before creating the next meeting in that series.

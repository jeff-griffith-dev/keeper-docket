# Docket — Portable Stack (`src/docket-portable`)

Python / **FastAPI** / **SQLAlchemy 2.0** implementation of the **Docket** REST API (Goal Line 2, `INT-004`), built from the exact same domain model ([docs/01-spec/docket-domain-model.md](../../docs/01-spec/docket-domain-model.md)), OpenAPI contract ([docs/01-spec/docket-openapi.yaml](../../docs/01-spec/docket-openapi.yaml)), and ADRs as `src/docket-azure` (.NET 9).

## Highlights
- **All 26 OpenAPI paths + `/health` + `/docs` (Swagger UI):** exact camelCase JSON parity, RFC 7807 `application/problem+json` error codes, seeded dev stub user (`00000000-0000-0000-0000-000000000001`), and 6 protected system labels (`403 SYSTEM_LABEL`).
- **Full domain invariants:** pre-creation gate (`409 UNRESOLVED_DRAFTS_EXIST`), mechanical carry-forward, ADR-006 (`Adhoc → Recurring` defer promotion + `409 UNRESOLVED_ITEMS` finalization blocker), ADR-007 (`GET /users`, `sourceActionItemId` cycle guard, series-scoped `/history`), phase-aware hydrated notes (`Meeting` / `PostMeeting`), and dev-only `X-Dev-User-Id` acting-user identity.
- **SQLite in dev, PostgreSQL in production (ADR-001):** defaults to `sqlite:///docket-portable-dev.db` for zero-dependency local dev, and ships `psycopg` + `docker-compose.yml` for PostgreSQL 16.
- **Drop-in 2×2 interoperability:** swap `DOCKET_BASE_URL=http://localhost:57528` and both `keeper-portable` (Python), `stack-azure` (.NET 10), and `keeper-web` work with **zero code changes**.

## Setup & Run

```powershell
cd src\docket-portable
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy env.template .env   # optional — defaults to SQLite on :57528
.\.venv\Scripts\python.exe run.py
```

- Health: `http://localhost:57528/health`
- Interactive OpenAPI docs: `http://localhost:57528/docs`
- Or launch any stack combination from the repo root:
  ```powershell
  .\start-dev.ps1 -DocketStack portable -KeeperStack portable   # 100% Python portable stack
  .\start-dev.ps1 -DocketStack portable -KeeperStack azure      # Cross-stack (.NET 10 Keeper + Python Docket)
  ```

## Running with PostgreSQL 16 (Docker)

```powershell
cd src\docket-portable
docker compose up -d
$env:DATABASE_URL = "postgresql+psycopg://docket:docket@localhost:5433/docket"
.\.venv\Scripts\python.exe run.py
```

## Tests

```powershell
cd src\docket-portable
.\.venv\Scripts\pytest.exe -v
```

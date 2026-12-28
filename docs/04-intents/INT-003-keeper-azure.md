# INT-003: Keeper — Azure Stack (Goal Line 2, Part 1)

**Status:** Done (2026-12-28 — 26/26 Azure Keeper tests, 18/18 Portable Keeper tests, 180/180 Docket tests, live Azure AI Foundry `gpt-4o` evals 1.0/1.0 across all 3 fixtures, and 45/45 live full-stack swap & Foundry E2E checks passing)  
**Originator:** Jeff Griffith  
**Drafted:** 2026-12-27  
**Goal Line:** Goal Line 2 (Part 1 of 2) — build the Azure-native Keeper implementation (`src/stack-azure/`, C# / .NET 9) from the same stack-neutral specs, prompts, evals, and HTTP contracts proved in Goal Line 1. Followed by `INT-004` (Portable Docket in Python).

> **Related docs:** [INT-003-plan.md](INT-003-plan.md) · [INT-001-keeper-capture.md](INT-001-keeper-capture.md) · [INT-002-whats-new.md](INT-002-whats-new.md) · [ADR-001](../02-architecture/ADR-001-two-stack.md) · [ADR-002](../02-architecture/ADR-002-keeper-docket-split.md) · [ADR-004](../02-architecture/ADR-004-ai-orchestration.md) · [ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md)

---

## 1. Problem

Goal Line 1 shipped a working, tested product on one stack (`docket-azure` + `keeper-portable` + `keeper-web`), covering commitment capture (`INT-001`) and the deterministic "What's New" daily briefing (`INT-002`).

That proves the product works on one runtime. It does not yet prove ADR-001's core claim:

> *The bottleneck is no longer implementation speed or platform lock-in — it is the quality of the thinking, the domain model, and the contracts. A second stack built from the exact same specs, prompts, schemas, and evals should drop in cleanly.*

Today `src/stack-azure/` and `src/core/` are placeholder READMEs, and the stack-neutral prompts and eval suite still live inside `src/keeper-portable/`.

## 2. Desired outcome

1. **Promote stack-neutral assets into `src/core/` (ADR-001)**
   - Move canonical `prompts/` (`extract_commitments.v1.md`, `extract_commitments.v1.schema.json`, `whats_new.v1.schema.json`) and `evals/` (fixtures + `run_evals.py`) into `src/core/` so both Keeper stacks share a single source of truth.
   - Extend `src/core/evals/run_evals.py` so it can score either `keeper-portable` or `stack-azure` against the exact same fixtures and rubric.
   - Keep `keeper-portable` working and 100% green against `src/core/`.

2. **Build Keeper — Azure Stack (`src/stack-azure/`, C# / .NET 9)**
   - **AI orchestration (ADR-004):** Use **Microsoft Agent Framework** (`Microsoft.Agents.AI` + `Microsoft.Agents.AI.OpenAI`) wrapping `AzureOpenAIClient` → `IChatClient` → `ChatClientAgent`, configured for **Azure OpenAI / Azure AI Foundry**, loading `src/core/prompts/extract_commitments.v1.md` and strictly validating output against `extract_commitments.v1.schema.json`.
   - **Full HTTP contract parity (`INT-001` + `INT-002`):** Implement `/health`, `/proposals*`, `/whats-new`, `/whats-new/ack`, `/watches*`, and `/reminders*` with identical JSON shapes and semantics to `keeper-portable`, backed by EF Core + SQLite (`keeper-azure-staging.db`, ready to swap to Azure SQL via connection string).
   - **Zero UI rewrite in `keeper-web`:** Changing `KEEPER_BASE_URL` in `keeper-web` to point at `stack-azure` makes `/app/attention`, `/app/review`, `/app/minutes`, `/app/item`, and `/app/series` work identically without modifying browser or proxy code.
   - **Intake-only Teams / Bot endpoint (ADR-008):** Expose `POST /api/messages` via the **Microsoft 365 Agents SDK** (`Microsoft.Agents.Hosting.AspNetCore`, the .NET 9 successor to Bot Framework SDK v4). Accepts Teams / Bot Framework Emulator messages or `.txt`/`.md` attachments, stages a proposal via the same pipeline, and replies with a summary + link to `keeper-web/app/review`. Optional when Azure Bot credentials are not set, and testable locally via Bot Framework Emulator and automated HTTP tests.
   - **Docket boundary preserved (ADR-002):** Talks to Docket strictly through its public REST API (`X-Dev-User-Id` forwarded in dev), with zero changes to `src/docket-azure/`.

## 3. Acceptance criteria

- [x] `src/core/prompts/` and `src/core/evals/` are the single canonical source of truth; `keeper-portable` unit tests remain **18/18 green**.
- [x] `src/stack-azure/Keeper.sln` builds cleanly on `.NET 10` (`Keeper.Core`, `Keeper.Infrastructure`, `Keeper.Api`, `Keeper.Tests`) and `dotnet test` passes 100% (**26/26**: extraction validation, meeting-date parsing, restart-safe SQLite staging, reconciliation, commit orchestration, self-correction retry, `whats_new.v1` schema compliance, watches/reminders, and `/api/messages` intake turn tests).
- [x] `src/stack-azure` uses Microsoft Agent Framework (`IChatClient` + `ChatClientAgent`) with Azure OpenAI / Azure AI Foundry (supporting both classic resource endpoints and Foundry `/openai/v1/` endpoints, via API key or `DefaultAzureCredential`).
- [x] Live extraction evals run against `stack-azure` using `src/core/evals/run_evals.py --target http --url http://127.0.0.1:3002` on Azure AI Foundry `gpt-4o` across all 3 fixtures (`bridge_meeting_1`: `1.0`/`1.0`, `4/4` owners/types/dates/quotes; `bridge_meeting_2`: `1.0`/`1.0`, `2/2` owners/types/dates/quotes; `date_and_role_edge_cases`: `1.0`/`1.0`, `1/1`, forbidden `[]`, exit code `0`).
- [x] Live full-stack E2E (`keeper-web` → `stack-azure` → `docket-azure`) passes **31/31** swap checks + **14/14** live Azure AI Foundry Teams `/api/messages` → review → `422` unresolved-owner gate → commit → provenance note → What's New checks with **zero changes to `keeper-web` UI**.
- [x] `POST /api/messages` handles Bot Framework / Teams activities (help prompt, transcript paste → staged proposal + review link, zero writes to Docket before confirmation) and works locally without requiring an Azure Bot registration.
- [x] `src/docket-azure/` remains untouched (`dotnet test` still **180/180 green**).
- [x] `start-dev.ps1` supports `-KeeperStack portable|azure`, and `README.md`, `RUNNING.md`, `CHANGELOG.md`, and ADR notes (ADR-001/ADR-004 update for Microsoft 365 Agents SDK & Agent Framework findings) are updated.

## 4. Affected systems

- `src/core/` — Promoted canonical `prompts/` and `evals/` + multi-target `run_evals.py`.
- `src/keeper-portable/` — Updated prompt/eval path references to `src/core/` only (no behavior change).
- `src/stack-azure/` — New .NET 9 Keeper solution (`Keeper.sln`: `Keeper.Core`, `Keeper.Infrastructure`, `Keeper.Api`, `Keeper.Tests`).
- `start-dev.ps1`, `README.md`, `RUNNING.md`, `CHANGELOG.md`, `docs/02-architecture/` (amendment notes as needed).
- `src/docket-azure/` & `src/keeper-web/` — **No product changes expected** (proves the contract boundary).

## 5. Constraints

- **Docket stays untouched (ADR-002):** Public REST API only; no Keeper-specific Docket endpoints or schema changes.
- **No write before confirmation (ADR-008):** Teams `/api/messages` is intake and status only; review and commit happen in `keeper-web`.
- **Microsoft Agent Framework first (ADR-004):** Start with `IChatClient` + `ChatClientAgent`. Only descend to lower abstractions if the framework blocks a requirement, and record any descent as an ADR-004 amendment.
- **No secrets committed:** Azure OpenAI endpoints, API keys, and local SQLite `.db` files stay in ignored `.env` / user-secrets / local config only.

## 6. Out of scope (for INT-003)

- Portable Docket in Python (`src/docket-portable/`) — queued next as `INT-004` (Goal Line 2, Part 2).
- Live Azure cloud deployment (Azure Container Apps, Azure SQL provisioning, Azure Bot Service registration, Teams app sideloading).
- Conversational Teams `"@Keeper what's up today?"` commands or scheduled digests (future agentic layer on top of `GET /whats-new`).
- Production Entra ID / JWT auth replacement for `StubCurrentUserService`.

## 7. Resolved decisions (2026-12-27)

1. **Goal Line 2 sequencing:** Build Keeper — Azure Stack first (`INT-003`), then Portable Docket in Python (`INT-004`).
2. **LLM provider:** Azure OpenAI / Azure AI Foundry via Microsoft Agent Framework (`IChatClient` + `ChatClientAgent`); endpoint and deployment already provisioned.
3. **Teams channel scope:** Include intake-only `POST /api/messages` using Microsoft 365 Agents SDK (`Microsoft.Agents.Hosting.AspNetCore`), optional when unconfigured and testable locally via Bot Framework Emulator and unit/integration tests.
4. **Shared contracts location:** Promote `prompts/` and `evals/` into `src/core/` per ADR-001 so both stacks share one canonical source of truth and one eval runner.

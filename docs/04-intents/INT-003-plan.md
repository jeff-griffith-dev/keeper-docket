# INT-003 Plan: Keeper — Azure Stack (.NET 9 + Microsoft Agent Framework + M365 Agents SDK)

**Intent:** [INT-003-keeper-azure.md](INT-003-keeper-azure.md)  
**Status:** Complete (2026-12-28) — Phases 0–5 verified (`Keeper.Tests` 26/26, `keeper-portable` 18/18, `Docket.Tests` 180/180, live Azure AI Foundry `gpt-4o` evals 1.0/1.0 across all 3 fixtures, 31/31 swap E2E + 14/14 live Teams→Commit→What's New E2E passing)  
**Date:** 2026-12-27  
**Related ADRs:** [ADR-001](../02-architecture/ADR-001-two-stack.md) · [ADR-002](../02-architecture/ADR-002-keeper-docket-split.md) · [ADR-004](../02-architecture/ADR-004-ai-orchestration.md) · [ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md)

---

## Summary of Phases

| Phase | Target | Gate to exit |
|---|---|---|
| **0** | `src/core/` & `src/keeper-portable/` — Promote canonical `prompts/` and `evals/` to `src/core/`; add multi-target HTTP mode to `run_evals.py` | `keeper-portable` `unittest` 18/18 green; `src/core/evals/run_evals.py --dry-run` green |
| **1** | `src/stack-azure/` — .NET 9 solution scaffold (`Keeper.sln`), EF Core + SQLite store, typed `DocketClient` | `dotnet test` green for persistence (incl. restart survival) and `DocketClient` tests |
| **2** | `src/stack-azure/` — Microsoft Agent Framework extractor (`Azure.AI.OpenAI` → `IChatClient` → `ChatClientAgent`), schema validation, reconciliation, commit writer, `/health` & `/proposals*` endpoints | `dotnet test` green for extraction validation, date parsing, reconciliation, commit, and `/proposals*` API parity |
| **3** | `src/stack-azure/` — Deterministic `BriefingService` (`whats_new.v1`), `/whats-new*`, `/watches*`, `/reminders*` endpoints | `dotnet test` green including strict `whats_new.v1.schema.json` validation & timezone/403 edge cases |
| **4** | `src/stack-azure/` — Intake-only Teams / M365 Agents endpoint (`POST /api/messages` via `Microsoft.Agents.Hosting.AspNetCore`, ADR-008) | `dotnet test` green for `/api/messages` help prompt, transcript staging, error handling, and zero-Docket-write guarantee |
| **5** | Live Azure OpenAI evals, full-stack E2E (`keeper-web` → `stack-azure` → `docket-azure`), `start-dev.ps1` switch, docs/ADRs/CHANGELOG | Live eval comparison recorded; full-stack E2E green with zero `keeper-web` UI edits; `docket-azure` still 180/180 green |

---

## Phase 0 — Promote Stack-Neutral Core (`src/core/`)

Per ADR-001, shared contracts and evals live in `src/core/` rather than inside one stack's directory.

### 0.1 Move canonical assets
- Move `src/keeper-portable/prompts/` → `src/core/prompts/`:
  - `extract_commitments.v1.md`
  - `extract_commitments.v1.schema.json`
  - `whats_new.v1.schema.json`
- Move `src/keeper-portable/evals/` → `src/core/evals/`:
  - `fixtures/bridge_meeting_1.{txt,expected.json}`
  - `fixtures/bridge_meeting_2.{txt,expected.json}`
  - `fixtures/date_and_role_edge_cases.{txt,expected.json}`
  - `run_evals.py`
- Update `src/core/README.md` to document the shared prompt, schema, and eval suite.

### 0.2 Update `keeper-portable` references & multi-target eval runner
- Update `PROMPT_PATH` in `src/keeper-portable/src/keeper/claude.py` (and `test_briefing.py` schema path) to resolve `src/core/prompts/`.
- Extend `src/core/evals/run_evals.py`:
  - `--target portable` (default): calls `keeper.claude.extract_commitments` directly (Goal Line 1 behavior).
  - `--target http --url http://localhost:3002`: posts each fixture transcript + `meetingDate` to `POST {url}/proposals` (`sourceChannel: "eval"`), scores `proposal["extraction"]` with the exact same `score_fixture()` rubric, and discards the temporary proposal via `POST {url}/proposals/{id}/discard`. Zero special eval-only endpoints required.
- **Gate:** `keeper-portable` `unittest` **18/18 passed**; `python src/core/evals/run_evals.py --dry-run` passes all 3 fixtures.

---

## Phase 1 — Solution Scaffold, Persistence & Docket Client (`src/stack-azure/`)

Mirror `src/docket-azure/` conventions (.NET 9, nullable enabled, clean layering, Minimal APIs, xUnit + FluentAssertions + `WebApplicationFactory`).

### 1.1 Solution layout
```
src/stack-azure/
├── Keeper.sln
├── README.md
├── env.template                        ← Azure OpenAI, Docket, Keeper port & optional Teams settings
└── src/
    ├── Keeper.Core/                    ← Contracts, DTOs, validation, reconciliation, briefing, commit orchestration
    ├── Keeper.Infrastructure/          ← EF Core SQLite store, Agent Framework extractor, typed DocketClient
    ├── Keeper.Api/                     ← .NET 9 Minimal API (:3002 default; configurable via ASPNETCORE_URLS) + Teams /api/messages
    └── Keeper.Tests/                   ← xUnit + WebApplicationFactory + SQLite integration tests
```

### 1.2 Persistence (`KeeperDbContext` + `SqliteStagingStore`)
- EF Core 9 + `Microsoft.EntityFrameworkCore.Sqlite` (local file `keeper-azure-staging.db`, configurable via `ConnectionStrings:Keeper` or `KEEPER_STAGING_DB` so Azure SQL is a provider swap later).
- Four tables mirroring `keeper-portable`'s exact semantics:
  - `proposals` (`Id`, `Status`, `SourceChannel`, `ChannelRef`, `SeriesId`, `MeetingDate`, `RawTranscript`, `ExtractionJson`, `ReviewJson`, `CommittedMinutesId`, `CommitResultJson`, `CreatedAt`, `UpdatedAt`)
  - `user_briefing_state` (`UserId`, `LastCheckedAt`, `UpdatedAt`)
  - `watched_items` (`UserId`, `ActionItemId`, `Note`, `LastKnownStatus`, `SeriesId`, `SeriesName`, `MinutesId`, `TopicTitle`, `CreatedAt`, `UpdatedAt`)
  - `reminders` (`Id`, `UserId`, `ActionItemId`, `RemindOn`, `Note`, `Status`, `CreatedAt`, `UpdatedAt`)
- Automatic `EnsureCreated()` on startup for zero-friction local dev and test isolation.

### 1.3 Typed Docket REST Client (`DocketClient : IDocketClient`)
- Calls Docket's public REST API only (ADR-002):
  - Users: `GET /users`, `GET /users/{id}`, `GET /users/{id}/open-items`
  - Series: `GET /series`, `GET /series/{id}`
  - Minutes & Topics: `GET /series/{id}/minutes?status=Draft`, `GET /minutes/{id}`, `POST /minutes`, `POST /minutes/{id}/topics`
  - Action Items & Notes: `GET /action-items/{id}`, `GET /action-items/{id}/history`, `POST /topics/{id}/action-items`, `PATCH /action-items/{id}`, `POST /action-items/{id}/notes`
- Forwards `X-Dev-User-Id` per call when `actingUserId` is supplied.
- Configurable `Docket:SslVerify` (`DOCKET_SSL_VERIFY`, default `true` fail-closed; `false` allowed explicitly for local dev self-signed HTTPS certs).
- **Gate:** `dotnet build` and `dotnet test` pass store CRUD, restart persistence, and `DocketClient` HTTP mock tests.

---

## Phase 2 — Microsoft Agent Framework Extractor & Capture API (`INT-001` Parity)

### 2.1 AI Extractor (`AzureAgentCommitmentExtractor : ICommitmentExtractor`)
- Packages (GA stable on NuGet):
  - `Microsoft.Agents.AI` (`1.29.0`)
  - `Microsoft.Agents.AI.OpenAI` (`1.29.0`)
  - `Azure.AI.OpenAI` (`2.1.0` or transitive compatible version)
  - `Azure.Identity`
- Wiring (per ADR-004):
  - Construct `AzureOpenAIClient` from `AzureOpenAI:Endpoint` (`AZURE_OPENAI_ENDPOINT`) + either `AzureOpenAI:ApiKey` (`AZURE_OPENAI_API_KEY`, `ApiKeyCredential`) or `DefaultAzureCredential` when API key is omitted.
  - Obtain `IChatClient` for `AzureOpenAI:Deployment` (`AZURE_OPENAI_DEPLOYMENT`) and wrap in `ChatClientAgent` with `Instructions` loaded from `src/core/prompts/extract_commitments.v1.md` (resolved cleanly via configurable path or repo-relative fallback).
  - Prompt input includes `meeting_date: <YYYY-MM-DD>` (or unknown anchor note) + transcript, identical to `keeper-portable`.
  - Strip optional markdown code fences, deserialize JSON, and run strict `ExtractionValidator` (matching every rule in `extract_commitments.v1.schema.json`: `Adhoc`/`Recurring` only, `person`/`role_or_unknown`, priority `1..5`, `YYYY-MM-DD` date validation, non-empty `evidence_quote`).

### 2.2 Core Capture Services (`Keeper.Core`)
- `TranscriptDateParser`: parses `Date: ...` headers (ISO, Month DD YYYY, ordinal suffixes, MM/DD/YYYY) into `YYYY-MM-DD`.
- `ReconcileService`:
  - `MatchUserSuggestion`: exact displayName/email-local-part match, then unique first-name match — `person` only (`role_or_unknown` always returns `null`).
  - `FindDraftItemMatch`: stop-word-filtered keyword overlap (`>= 2` shared words) against `Open`/`Deferred` Draft items.
  - `BuildReviewItems`: builds identical editable proposal review items (`id`, `accepted`, `topicTitle`, `topicType`, `title`, `responsibleName`, `ownerType`, `responsibleId`, `dueDate`, `dueDateNote`, `priority`, `absentHint`, `evidenceQuote`, `matchAction`, `matchedActionItemId`, `matchedActionItemTitle`, `sourceActionItemId`).
- `TranscriptStagingService`: orchestrates date anchor → `ICommitmentExtractor` → optional best-effort Docket context fetch (never fails staging if Docket is unreachable; auto-selects series only if exactly one `Active` series exists) → `ReconcileService` → `IStagingStore.CreateProposal`.
- `CommitService`:
  - Validates `pending_review`, `seriesId`, `meetingDate`, `>= 1` accepted item, resolved `responsibleId` for `create_new`, valid `topicType` & priority `1..5`, `matchedActionItemId` for `update_existing`.
  - Reuses existing Draft Minutes or creates one (`scheduledFor` at noon UTC `YYYY-MM-DDT12:00:00+00:00`).
  - Creates topics / action items (with `assignedInAbsentia` and `sourceActionItemId`) or updates matched items, and appends `meeting`-phase provenance notes.
  - Returns `207` and leaves proposal `pending_review` if any item errors; otherwise marks `committed`.

### 2.3 Capture HTTP Endpoints (`Keeper.Api`)
- `GET /health` → `{ status, service: "keeper-azure", stack: "azure", teamsEnabled, stagingDb }`
- `GET /proposals?status=`
- `POST /proposals` → `201` (or `400` / `422`)
- `GET /proposals/{id}` → `200` / `404`
- `PATCH /proposals/{id}` → updates `seriesId` / `meetingDate` / `review`; re-reconciles automatically if `seriesId` changed without explicit `review` (`409` if not `pending_review`)
- `POST /proposals/{id}/commit` → `200` / `207` / `404` / `422` / `502`
- `POST /proposals/{id}/discard` → `200` / `404` / `409`
- Scalar OpenAPI explorer at `/scalar/v1` in Development.
- **Gate:** `dotnet test` green across validator, reconciler, commit service, and `/proposals*` HTTP contract tests.

---

## Phase 3 — Deterministic "What's New" Briefing, Watches & Reminders (`INT-002` Parity)

### 3.1 `BriefingService` (`Keeper.Core`)
Exact parity with `src/keeper-portable/src/keeper/briefing.py` and `src/core/prompts/whats_new.v1.schema.json`:
- Resolves acting user from `X-Dev-User-Id` header → `?userId=` query param → `Docket:StubUserId` (`00000000-0000-0000-0000-000000000001`).
- Computes `today` (injectable via `?today=YYYY-MM-DD`) and `cutoff` (`lastCheckedAt` or `now - 7 days` on first visit).
- Fetches users map, user open items + action item details, watched item live details (with history fallback for `seriesName`/`topicTitle`/`minutesId`, graceful `inaccessible: true` on `403`/`404`), pending proposals, and active reminders.
- Emits identical `whatsNew` event kinds (`assigned_in_absentia`, `new_assignment`, `carried_forward`, `new_note`, `watched_status_change`, `pending_proposal`) sorted newest-first, urgency buckets (`overdue`, `dueToday`, `dueThisWeek`, `onTrack`, `noDate`), `reminders.dueNow/upcoming`, `pendingProposals`, `watching`, and `summary` counts.

### 3.2 Briefing HTTP Endpoints (`Keeper.Api`)
- `GET /whats-new?today=&userId=`
- `POST /whats-new/ack`
- `GET /watches`, `POST /watches` (captures `lastKnownStatus` from Docket if omitted), `DELETE /watches/{actionItemId}` (`204`/`404`)
- `GET /reminders?includeDismissed=true`, `POST /reminders` (upserts active reminder for `(userId, actionItemId)`), `DELETE /reminders/{reminderId}` (marks `dismissed`)
- **Gate:** `dotnet test` green, including JSON Schema validation of serialized `/whats-new` payloads against `src/core/prompts/whats_new.v1.schema.json`.

---

## Phase 4 — Intake-Only Teams / Microsoft 365 Agents Endpoint (`POST /api/messages`, ADR-008)

### 4.1 Microsoft 365 Agents SDK Integration
- Package: `Microsoft.Agents.Hosting.AspNetCore` (`1.10.90`, GA successor to deprecated Bot Framework SDK v4).
- Implement `KeeperTeamsAgent` (`AgentApplication`) handling incoming message activities:
  - Short message (≤ 200 chars, no text attachment): replies with concise help text explaining how to paste a transcript or attach `.txt`/`.md`, and reminding that review/confirmation happens in Keeper (`keeper-web`).
  - Transcript message (> 200 chars) or `.txt`/`.md` attachment: calls `TranscriptStagingService` (`sourceChannel: "teams"`, `channelRef: "{conversationId}:{activityId}"`), formats a channel-safe summary (`Staged N commitment(s)...`) with a direct link to `{KeeperWebUrl}/app/review?id={proposalId}`, and replies in the conversation — **never writing to Docket**.
  - Extraction error: replies with a clear error message without crashing the turn.
- Map `POST /api/messages`:
  - Controlled cleanly via config (`Teams:Enabled`, default `true` in Development with anonymous local Emulator support when no Azure Bot `ClientId` is configured; authenticated when MSAL/Entra bot connection config is supplied).
- **Gate:** `dotnet test` green for `/api/messages` activity POSTs (help turn, transcript turn → persisted `pending_review` proposal with `sourceChannel: "teams"`, zero Docket writes, error turn).

---

## Phase 5 — Live Evals, Full-Stack E2E Swap & Wrap-Up

### 5.1 Live Azure OpenAI Extraction Evals
- Run `python src/core/evals/run_evals.py --target http --url http://localhost:3002` against Jeff's Azure OpenAI / Foundry deployment.
- Compare scores (`recall`, `precision`, `ownerNameCorrect`, `ownerTypeCorrect`, `dateCorrect`, `quotesGrounded`, `forbiddenHits`) side-by-side against Goal Line 1 (`claude-sonnet-4-6`).

### 5.2 Live Full-Stack Swap Test (`keeper-web` → `stack-azure` → `docket-azure`)
- Point `keeper-web` (`KEEPER_BASE_URL=http://localhost:3002`) at `stack-azure` with **zero changes to `keeper-web`**.
- Run end-to-end verification across both `INT-001` (stage → review → unresolved owner `422` → commit → provenance note → carry-forward reconciliation) and `INT-002` (What's New, Mark caught up, Watch, Personal Reminder, real dev user switching between *Jeff Griffith* and *Priya Patel*).
- Verify `src/docket-azure/` `dotnet test` remains **180/180 green**.

### 5.3 Tooling & Paper Trail
- Update `start-dev.ps1` with `-KeeperStack portable|azure` parameter (defaults to `portable` or passes `KEEPER_BASE_URL` cleanly to `keeper-web`).
- Write `src/stack-azure/README.md` and `src/stack-azure/env.template`.
- Update `README.md`, `RUNNING.md`, `CHANGELOG.md`, `INT-003-keeper-azure.md` (`Done`), and `INT-003-plan.md` (`Complete`).
- Record ADR-001 / ADR-004 amendment notes reflecting actual GA packages (`Microsoft.Agents.AI` 1.29.0, `Microsoft.Agents.Hosting.AspNetCore` 1.10.90 as Bot Framework SDK v4's successor) and any practical lessons from Microsoft Agent Framework.

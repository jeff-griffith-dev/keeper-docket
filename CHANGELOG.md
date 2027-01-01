# Changelog

All meaningful changes to this project are documented here.  
Format: `## [date] — description` followed by what was done, why, and what comes next.

The philosophy: this log reflects what was *actually done*, not what was planned.  
If something isn't here, it doesn't exist yet.

---

## [2026-02-22] — Project Established

### What happened
- Repository created at `github.com/jeff-griffith-dev/keeper-docket`
- Full folder structure scaffolded
- README written with honest current-state status table
- CHANGELOG initialized (this entry)
- Architecture Decision Records created for the two foundational decisions:
  - [ADR-001: Two-Stack Implementation](docs/02-architecture/ADR-001-two-stack.md)
  - [ADR-002: Keeper/Docket Split](docs/02-architecture/ADR-002-keeper-docket-split.md)
  - [ADR-003: Docket as Standalone API](docs/02-architecture/ADR-003-docket-standalone-api.md)
- 4Minitz archaeology notes initialized

### Why
The project does not begin when the first line of code is written.  
It begins when the reasoning is recorded. These files are the first evidence.

### What comes next
- Complete the 4Minitz archaeology: clone, run, diagram the data model
- Write the feature spec derived from what 4Minitz got right
- Draft the Docket domain model: MeetingSeries / Minutes / Topics / ActionItems / Owners
- Publish Post 1 on the blog — motivation, plan, and first evidence

---

## [2026-02-23] — Archaeology and Start Docket Design

### What happened
- 4Minitz repository cloned and user interface reviewed
- Feature spec completed
- Complete domain model design

### Why
There were several important questions about what happens when a meeting is over that needed to be answered.  

### What comes next
- Document the archaeology results
- Draft the Docket domain model: MeetingSeries / Minutes / Topics / ActionItems / Owners
- Publish Post 1 on the blog — motivation, plan, and first evidence

---

## [2026-02-24] — Docket Implementation and Testing

### What happened
- Docket data model and APIs completed
- Catchup the documentation
  - [00-archaeology/README.md](docs/00-archaeology/README.md)
- Architecture Decision Records created after considering changes to the Azure platform:
  - [ADR-004: AI Orchestration Layer](docs/02-architecture/ADR-004-ai-orchestration.md)
- Architecture Decision Records created after considering the question "Is an Engagement one meeting or many":
  - [ADR-005: MeetingSeries Scope and Engagement-Level Grouping](docs/02-architecture/ADR-005-meetingseries-scope.md)
- Published Post 1 on the blog — motivation, plan, and first evidence

### Why
The data model design highlighted several questions about "What are Minutes?" and "What happens to defered/abandoned items when a meeting is finalized?"

### What comes next
- Clean up the Docket code and write test code for it
- Start the Azure implementation for Keeper

---

## [2026-02-26] — Docket API Contract, State Machine and Workflow Testing, Start Keeper

### What happened
Claude and I have been building out test suites to validate and verify that Docket does what we expect it to do. I've learned from other projects that AI, like people, doesn't like to write validation code. There's some justification for this; I've seen functions with 80 lines of validation code that precede the three lines of code that do the work of the function. This was the time to write them; before there's a lot of code that breaks when an API has to change. And they provide examples for others who want to use Docket stand-alone.

- [ADR-006-open-items-non-recurring-topics-at-finalization](docs/02-architecture/ADR-006-open-items-non-recurring-topics-at-finalization.md) committed
- 41 state machine tests
-  9 workflow tests
- 13 carry-forward tests
-  2 finalization gate tests
- 46 contract tests
- 56 integration/other tests 

  167 tests, all green.

- Keeper for Slack completed
- 4 prototype web pages for Keeper Desktop client

### Why
These test suites verify that the 38 endpoints do what we say they do, and they validate that what we said they do is the right thing to be doing. They also provide useful commentary about the design and provide examples.

The contract tests found four missing validations that were fixed, two authorization behaviors clarified (403 vs 404) and the semantics of one history endpoint were pinned down (ActionItems history returns a list containing the item with an empty history, not an empty list).

From Claude: "The contract tests caught real gaps — missing validation, wrong status codes, a carry-forward implementation that didn't match the intended design for human-deferred items. Those are exactly the kinds of bugs that would have been painful to diagnose from the Keeper side.
Docket is solid. The API speaks the right language, the state machine is correct, the carry-forward audit trail works as designed, and the test suite gives anyone a clear green/red signal on the full surface."

The original plan was to implement Keeper on the Microsoft platform first. However, there are real costs to setting that up and it wasn't clear how much time it would take to get the first-article running. As a result, I shifted to the Python/Slack stack. It took less than than one hour from concept to parsing a transcript into Docket to put that version of Keeper together. But, once I had data from Keeper in Docket, the other half of the problem had to be addressed; how do I see the items that have been assigned to me. So, Claude and I got busy creating the prototype pages for the web client.

### What comes next
- Wire up the Keeper web client

---

## [2026-12-26] — Goal Line 1 Review, Carry-Forward Invariant, Persistent Staging & Review Console (INT-001)

### What happened
- **Phase 0 (`9226433`) — Intent, ADRs & Spec Alignment**
  - Approved [INT-001-keeper-capture.md](docs/04-intents/INT-001-keeper-capture.md) and added [INT-001-plan.md](docs/04-intents/INT-001-plan.md).
  - Locked Goal Line 1 (one working, tested stack with stack-neutral specs & evals) ahead of Goal Line 2 (second stack proving stack independence).
  - Amended [ADR-006](docs/02-architecture/ADR-006-open-items-non-recurring-topics-at-finalization.md) with the *No Item May Disappear* rule (`Adhoc → Recurring` promotion on defer; `FinalizeMinutes` blocks both `Open` and `Deferred` on non-`Recurring` topics).
  - Added [ADR-007](docs/02-architecture/ADR-007-user-lookup-and-source-action-item-id.md) (`GET /users` + `sourceActionItemId` validation) and [ADR-008](docs/02-architecture/ADR-008-channels-vs-keeper-review-boundary.md) (channels = intake & status only; review & confirm in Keeper before writing to Docket).
  - Synced `docket-openapi.yaml`, `docket-domain-model.md`, `docket-feature-spec.md`, `README.md`, and `.gitignore` (fixed accidental ignore of `src/keeper-portable/src/keeper/__init__.py`; ignored `.venv/` and `*.db*`).
- **Phase 1 (`4699610`) — Docket Fixes (`src/docket-azure/`)**
  - Fixed inverted `participant != null` check in `MinutesEndpoints.AddAttendee` (non-participants → `404`, `Informed` → `422`, valid `Moderator`/`Invited` → `201`).
  - Implemented `Adhoc → Recurring` promotion when deferring an ActionItem; expanded `FinalizeMinutes` gate to block both `Open` and `Deferred` on non-`Recurring` topics.
  - Added `GET /users` with optional `?email=` and `?q=` filters.
  - Added missing participant/moderator/invited auth checks (`AppendNote`, `ApplyLabel`, `RemoveLabel`, attendee endpoints), `.ThenInclude(n => n.Author)` eager loads, `SourceActionItemId` validation (same series, no self-ref/cycle), series-scoped cycle-guarded `GetActionItemHistory`, and camelCase JSON for `UnresolvedDraftsException`.
  - **Verification:** `dotnet test` — **176 passed, 0 failed, 0 skipped** (up from 167).
- **Phase 2 (`adf3892`) — Keeper Capture Backend (`src/keeper-portable/`)**
  - Fixed `requirements.txt` (added `flask`, removed unused `uvicorn`) and made `DOCKET_SSL_VERIFY` fail-closed.
  - Added versioned, stack-neutral prompt & schema (`prompts/extract_commitments.v1.md`, `prompts/extract_commitments.v1.schema.json`) anchored to `meeting_date`, using `Adhoc`/`Recurring` only and Docket's `1` (Critical)–`5` (Minimal) priority scale (fixing the inverted `1–4` scale).
  - Added `evals/` fixtures (`bridge_meeting_1` verbatim from Feb 26, synthetic `bridge_meeting_2`, `date_and_role_edge_cases`) and `evals/run_evals.py`.
  - Replaced write-before-confirm and in-memory `_pending` with SQLite `StagingStore` (`keeper-staging.db`), non-binding reconciliation helper (`reconcile.py`), confirmation-triggered writer (`commit.py`), intake-only Slack adapter (`app.py`), and HTTP `/proposals*` routes (`run.py`).
  - **Verification:** `unittest` — **12/12 passed** (`0.275s`); `evals/run_evals.py --dry-run` — all 3 fixtures OK.
- **Phase 3 (`67bdad8`) — `keeper-web` Review Console (`src/keeper-web/`)**
  - Added `keeper_proxy.py` (`/keeper/*` → Keeper API) and new `/app/review` page (`review.html`) matching the dark IBM Plex theme.
  - Replaced `'Dev User (Stub)'` with cached `GET /api/users` lookup in `minutes.html` and `item.html`.
  - Wired remaining `alert()` stubs (`openSeries`, *New series*, *New meeting*, *Add topic*, inline `+ add` / `+ item`, topic context menu, *Add note*, detailed `409 UNRESOLVED_ITEMS` blocker list, domain-accurate `Abandoned` message).
  - **Verification:** leftover stub scan = `NONE`; Flask smoke check = `200` on `/health`, `/pages`, and all 5 `/app/*` pages.

### Live product test & delivery prep (2026-12-26)
- **Retired model fix caught by live eval:** `claude-sonnet-4-20250514` was retired on `2026-06-15` (API returned `404`). Updated `DEFAULT_MODEL` in `src/keeper-portable/src/keeper/claude.py` and `env.template` to **`claude-sonnet-4-6`**.
- **Live Anthropic eval results (`python evals/run_evals.py`):**
  - `bridge_meeting_1`: recall `1.0`, precision `1.0`, owners `4/4`, owner types `4/4` (`Project Manager` → `role_or_unknown`), dates `4/4`, grounded quotes `4/4`.
  - `date_and_role_edge_cases`: recall `1.0`, precision `1.0`, owners `1/1`, dates `1/1`, grounded quotes `1/1`, forbidden vague items `[]`.
  - `bridge_meeting_2`: recall `1.0`, owners `2/2`, owner types `2/2`, dates `2/2`, grounded quotes `4/4`, precision `0.5` (also extracted the two carried-forward status updates from Meeting 1).
- **Live full-stack E2E test (`keeper-web :3001` → `Keeper :3000` → `Docket :57526`):** **ALL 44 checks passed** — `GET /users?q=`, no write before confirm, `role_or_unknown` blocking commit (`422`), `AddAttendee` working for real participant (`201`) & duplicate rejection (`409`), `meeting`-phase provenance notes with hydrated `author`, `409 UNRESOLVED_ITEMS` finalize gate, `Adhoc → Recurring` defer promotion, Meeting 2 auto-carry-forward, reconciliation `update_existing` (no duplicate), `assignedInAbsentia = true`, and 2-node `GET /action-items/{id}/history` lineage chain.
- **Unit tests re-verified:** Keeper `12/12` passed (`0.232s`); Docket `176/176` passed.
- **Delivery tooling:** Added [start-dev.ps1](start-dev.ps1) (one-command launcher for all 3 services) and [RUNNING.md](RUNNING.md) (setup, ports, `.env` keys, tests, workflow, troubleshooting).
- **Live Slack verification & review UX polish:**
  - Verified live Slack intake via ngrok forwarding to port `3000`.
  - Updated `src/keeper-web/src/review.html` so pasting/typing clears stale error banners, extraction shows an in-progress banner and spinner immediately, and unresolved-owner errors list clickable jump links that scroll to, highlight, and focus each offending item's owner dropdown.

### What comes next
- Use the app via `.\start-dev.ps1` and [RUNNING.md](RUNNING.md) (note: `http://127.0.0.1:3001` avoids Windows IPv6 `localhost` fallback latency).
- Draft Blog Post 4 with the clean end-to-end evidence and eval results.
- Decide whether `INT-002` (*"Keeper, what's up today?"* + reminders) precedes **Goal Line 2** (second stack).

---

## [2026-12-27] — "What's New" Daily Start, Personal Self-Reminders, Watch/Follow-Up & Real Dev Identities (INT-002)

### What happened
- **Intent & Plan (`docs/04-intents/`):** Drafted, approved, and completed [INT-002-whats-new.md](docs/04-intents/INT-002-whats-new.md) and [INT-002-plan.md](docs/04-intents/INT-002-plan.md) — building a purely deterministic, stack-neutral personal briefing foundation ahead of Goal Line 2 (second stack) and future agentic features.
- **Phase 1 — Dev-Only Real Identity (`src/docket-azure/`):**
  - Updated `StubCurrentUserService` and `Program.cs` (`AddHttpContextAccessor`) so `Development`/`Testing` environments honor an optional `X-Dev-User-Id` header (falling back to `StubUserId` when omitted or malformed, and ignored outside dev/test). Zero Docket schema or endpoint changes (ADR-002).
  - Added `DevIdentityTests.cs` covering acting-user `GET /users/{id}/open-items`, cross-user `403`, note `Author` attribution, and malformed-header fallback.
  - **Verification:** `dotnet test` — **180 passed, 0 failed, 0 skipped** (up from 176).
- **Phase 2 — Deterministic Briefing Backend & Personal SQLite State (`src/keeper-portable/`):**
  - Extended `docket.py` with `acting_user_id` header forwarding (`X-Dev-User-Id`) and public API wrappers `get_open_items`, `get_action_item`, and `get_action_item_history`.
  - Extended `staging.py` (`keeper-staging.db`) with three restart-safe personal tables: `user_briefing_state` (`last_checked_at` watermark), `watched_items`, and `reminders`.
  - Added `briefing.py` (`build_briefing`), stack-neutral contract schema `prompts/whats_new.v1.schema.json`, and HTTP routes in `run.py`: `GET /whats-new`, `POST /whats-new/ack`, `GET/POST /watches`, `DELETE /watches/<action_item_id>`, `GET/POST /reminders`, `DELETE /reminders/<reminder_id>`.
  - **Verification:** `unittest` — **18/18 passed** (`0.973s`; 6 new tests in `tests/test_briefing.py`).
- **Phase 3 — `keeper-web` Daily Start UI, User Switcher & Watch/Remind Controls (`src/keeper-web/`):**
  - Updated `docket_proxy.py` and `keeper_proxy.py` to forward `X-Dev-User-Id`; fixed `Flask(__name__, static_folder=None)` in `server/app.py` so `/static/keeper-user.js` serves from `src/static/` cleanly.
  - Added shared `src/static/keeper-user.js` across all 5 pages: topbar dev user switcher backed by `GET /api/users`, automatic `X-Dev-User-Id` injection on `/api/*` and `/keeper/*`, and Docket's true `1` (Critical)–`5` (Minimal) priority mapping (fixing leftover inverted priority labels in `attention.html`, `item.html`, and `minutes.html`).
  - Evolved `/app/attention` into **"What's New" (Daily Start)**: summary strip, *New Since Last Check* feed with **Mark caught up**, *My Personal Reminders* (snooze `+1d`/`+3d`, dismiss), *Pending Proposals Awaiting Review*, *My Commitments* (5 urgency groups + inline Note & Reminder modals), and *Following Up On (Watching)*.
  - Added explicit **☆ Watch / ★ Watching** and **🔔 Remind me** controls on `/app/item` and quick **☆ / ★** Watch toggles on `/app/minutes`.
- **Phase 4 — Live Full-Stack E2E Verification (`keeper-web` → `Keeper` → `Docket`):**
  - **35/35 checks passed** across real user identities (*Jeff Griffith* & *Priya Patel*): in-absentia assignment detection, *Mark caught up* watermark reset, cross-user note attribution (`new_note`), watching another participant's item, personal due-today reminder, `watched_status_change` detection when Priya completed her item, and clean dismiss/unwatch teardown.

### Why
Once commitments land in Docket, the daily question for a Keeper user is *"what's new since I last looked, what needs my attention today, and what am I waiting on?"* Building this as a purely deterministic, stack-neutral contract in Keeper (keeping Docket's schema clean) gives immediate daily utility in `keeper-web`, fixes dev testing with real user identities, and creates the exact structured foundation for Goal Line 2 (second stack) and future agentic/Slack briefings.

### What comes next
- Begin **Goal Line 2** (second stack built against the same OpenAPI contract, `INT-001` prompts/evals, and `INT-002` `whats_new.v1.schema.json` contract).
- Draft Blog Posts 4 & 5 (Goal Line 1 wiring story + ADR-005 real-world agency topology discovery).
- Revisit ADR-005 v2 schema only after real user feedback.

---

## [2026-12-28] — Goal Line 2 (Part 1): Shared Core & Keeper Azure Stack (`INT-003`)

### What happened
- **Intent, Plan & ADR Amendments (`docs/04-intents/`, `docs/02-architecture/`):**
  - Approved [INT-003-keeper-azure.md](docs/04-intents/INT-003-keeper-azure.md) and [INT-003-plan.md](docs/04-intents/INT-003-plan.md) sequencing Goal Line 2 as `INT-003` (Keeper — Azure Stack) followed by `INT-004` (Docket — Portable Stack in Python).
  - Amended [ADR-001](docs/02-architecture/ADR-001-two-stack.md) and [ADR-004](docs/02-architecture/ADR-004-ai-orchestration.md) with real-world Dec 2026 SDK findings: `Microsoft.Agents.AI` `1.29.0` (GA) targets `.NET 10` (`net10.0`), and deprecated Bot Framework SDK v4 is superseded by **Microsoft 365 Agents SDK** (`Microsoft.Agents.Hosting.AspNetCore` `1.10.90`).
- **Phase 0 — Shared Stack-Neutral Core (`src/core/`):**
  - Promoted `prompts/` (`extract_commitments.v1.md`, `extract_commitments.v1.schema.json`, `whats_new.v1.schema.json`) and `evals/` (fixtures + `run_evals.py`) from `src/keeper-portable/` into `src/core/`.
  - Extended `src/core/evals/run_evals.py` with `--target portable|http --url <base-url>` so both Keeper stacks are scored with the exact same rubric.
  - Fixed a wall-clock date flake in `src/keeper-portable/tests/test_briefing.py`.
  - **Verification:** `keeper-portable` `unittest` **18/18 passed**; `run_evals.py --dry-run` **3/3 fixtures OK**.
- **Phases 1–4 — Keeper Azure Stack (`src/stack-azure/`):**
  - Created `Keeper.sln` (`.NET 10`) with clean layering: `Keeper.Core`, `Keeper.Infrastructure`, `Keeper.Api`, `Keeper.Tests`.
  - **Persistence & Docket Client:** EF Core + SQLite (`SqliteStagingStore`) for restart-safe `proposals`, `user_briefing_state`, `watched_items`, and `reminders`; typed `DocketClient` calling Docket's public REST API only (`X-Dev-User-Id` forwarding, fail-closed `SslVerify` default).
  - **Microsoft Agent Framework Extractor (ADR-004):** `AzureAgentCommitmentExtractor` wrapping `AzureOpenAIClient` / Azure AI Foundry `/openai/v1/` `OpenAIClient` → `IChatClient` → `ChatClientAgent` (`Microsoft.Agents.AI` `1.29.0` + `Microsoft.Agents.AI.OpenAI` `1.29.0`), loading `src/core/prompts/extract_commitments.v1.md` with `ChatResponseFormat.Json`, `Temperature = 0f`, and a single validation-feedback self-correction retry (added after strict calendar validation caught `gpt-4o` occasionally emitting `2026-02-29` on a non-leap year). No descent to Semantic Kernel required.
  - **Full HTTP Contract Parity (`INT-001` + `INT-002`):** Implemented `/health`, `/proposals*`, `/whats-new*`, `/watches*`, `/reminders*`, plus Scalar OpenAPI docs (`/scalar/v1`) and `.env` loading.
  - **Teams Intake Endpoint (ADR-008):** Wired `KeeperTeamsAgent` via `Microsoft.Agents.Hosting.AspNetCore` (`1.10.90`) at `POST /api/messages` — intake & status only (stages proposals with `sourceChannel: "teams"` and replies with `keeper-web` review link; zero Docket writes; fail-closed auth with explicit dev/test emulator support).
  - **Verification:** `dotnet test src/stack-azure/Keeper.sln` — **26/26 passed**; `dotnet test src/docket-azure/Docket.sln` — **180/180 passed** (zero changes to `docket-azure`).
- **Phase 5 — Live Azure AI Foundry Evals, Full-Stack E2E & Tooling:**
  - Updated `start-dev.ps1` with `-KeeperStack portable|azure`, plus `src/stack-azure/README.md`, `RUNNING.md`, and `README.md`.
  - **Live Azure AI Foundry (`gpt-4o`) extraction evals (`src/core/evals/run_evals.py --target http --url http://127.0.0.1:3002`):**
    - `bridge_meeting_1`: recall `1.0`, precision `1.0`, owners `4/4`, owner types `4/4`, dates `4/4`, grounded quotes `4/4`, forbidden `[]`.
    - `bridge_meeting_2`: recall `1.0`, precision `1.0`, owners `2/2`, owner types `2/2`, dates `2/2`, grounded quotes `2/2`, forbidden `[]` *(vs. Goal Line 1 `claude-sonnet-4-6` recall `1.0` / precision `0.5`)*.
    - `date_and_role_edge_cases`: recall `1.0`, precision `1.0`, owners `1/1`, owner types `1/1`, dates `1/1`, grounded quotes `1/1`, forbidden `[]`.
  - **Live full-stack swap & capture E2E (`keeper-web :3001` → `stack-azure :3002` → `docket-azure :57526`):** **31/31** swap checks + **14/14** live Teams `/api/messages` (`gpt-4o`) → `keeper-web` review → `422` unresolved-owner gate → commit → provenance note → What's New checks passed with **zero changes to `keeper-web` UI or `docket-azure`**.

### What comes next
- Begin `INT-004` (Goal Line 2, Part 2): **Docket — Portable Stack** in Python against `docket-openapi.yaml`.
- Draft Goal Line 2 blog post covering Microsoft Agent Framework (`1.29.0`), M365 Agents SDK (`1.10.90`), the `.NET 10` runtime split across ADR-002's REST boundary, and the live `2026-02-29` self-correction catch.

---

## [2026-12-28] — Goal Line 2 Complete (Part 2): Docket Portable Stack in Python/PostgreSQL (`INT-004`)

### What happened
- **Intent & Plan (`docs/04-intents/`):** Approved and completed [INT-004-docket-portable.md](docs/04-intents/INT-004-docket-portable.md) and [INT-004-plan.md](docs/04-intents/INT-004-plan.md), finishing the full two-stack matrix promised in ADR-001.
- **Docket Portable Stack (`src/docket-portable/`):**
  - Implemented all **26 OpenAPI paths** from `docs/01-spec/docket-openapi.yaml` plus `/health` and `/docs` in Python using **FastAPI**, **SQLAlchemy 2.0**, **Pydantic v2**, and **uvicorn** (default `:57528`).
  - Full domain & error parity with `src/docket-azure`: contextual participant RBAC (`Moderator`, `Invited`, `Informed`) + atomic moderator transfer + single-moderator guard, pre-creation gate (`409 UNRESOLVED_DRAFTS_EXIST` camelCase `unresolvedMinutes`), mechanical carry-forward (recurring open topics, pinned global note, labels, `sourceActionItemId`), ADR-006 *No Item May Disappear* (`Adhoc → Recurring` defer promotion + `409 UNRESOLVED_ITEMS` `blockingItemIds`), ADR-007 (`GET /users?email=&q=`, `sourceActionItemId` cycle guard, series-scoped `/history`), `AddAttendee` guards, phase-aware `ActionItemNote` (`Meeting`/`PostMeeting`) with hydrated `author`, 6 protected system labels (`403 SYSTEM_LABEL`), RFC 7807 `application/problem+json` errors, and dev-only `X-Dev-User-Id` acting-user support.
  - Defaults to SQLite (`docket-portable-dev.db`) for zero-friction local dev, with `psycopg` driver support and `docker-compose.yml` for **PostgreSQL 16** (host port `5433` to avoid colliding with local Postgres on `5432`).
  - **Verification:** `pytest` — **12/12 passed**; **live PostgreSQL 16 smoke test** via `docker compose` passed across all 12 tables, seeds, ADR-006 defer promotion, mechanical carry-forward, and 2-node lineage history.
- **Live 2×2 Stack Interoperability Matrix E2E (zero code changes to `keeper-web`, `keeper-portable`, `stack-azure`, or `docket-azure`):**
  - **Pure Portable Stack (`keeper-web` → `keeper-portable` → `docket-portable`):** **6/6** checks passed (capture/ADR-006 defer promotion/carry-forward + What's New/Watch/Reminder/user switching).
  - **Cross-Stack (`keeper-web` → `stack-azure` `.NET 10` [live Foundry `gpt-4o`] → `docket-portable` Python):** **5/5** checks passed (Teams `/api/messages` staging → user reconciliation against Python Docket → commit + provenance notes into Python Docket → `.NET 10` What's New aggregating live Python Docket data).
- **Launcher & Docs:** Updated [start-dev.ps1](start-dev.ps1) with `-DocketStack azure|portable -KeeperStack portable|azure`, plus `src/docket-portable/README.md`, `README.md`, and `RUNNING.md`.

### Why
Building both Keeper and Docket twice from the same domain model, OpenAPI spec, prompts, and evals completes Goal Line 2 and proves ADR-001 empirically: any cell of the 2×2 stack matrix (`Azure` / `Portable` × `Keeper` / `Docket`) runs behind `keeper-web` with zero UI or cross-stack code edits.

### What comes next
- Draft Goal Line 2 blog posts documenting the two-stack proof, Microsoft Agent Framework (`1.29.0`) + M365 Agents SDK (`1.10.90`), live Foundry `gpt-4o` vs. Claude evals, and the 2×2 live interop matrix.
- Revisit ADR-005 v2 (`Engagement` grouping) or conversational Teams/Slack `"@Keeper what's up today?"` layered on top of `/whats-new`.

---

## [2026-12-30] — Appwalk Persona QA Fixes, Appwalk Skill, `ADR-009` & `ADR-010`

### What happened
- **ADR-009 & ADR-010 Spec Amendments (`docs/01-spec/`, `docs/02-architecture/`):**
  - Added [ADR-009: Post-Finalization Task Completion](docs/02-architecture/ADR-009-post-finalization-task-completion.md): finalized `Minutes` lock commitment definitions (`title`, `dueDate`, `priority`, `isRecurring`, `sourceActionItemId`, `defer`/`reopen` → `409 MINUTES_FINALIZED`), while allowing status-only `Open → Done` completion (`PATCH /action-items/{id}` with `{ "status": "done" }`) between meetings.
  - Added [ADR-010: Attendance Finalization Gate and Bidirectional `assignedInAbsentia` Sync](docs/02-architecture/ADR-010-attendance-finalization-gate-and-in-absentia-sync.md): draft Minutes start with `0` attendees (pre-meeting agenda pattern from 4Minitz); `POST /minutes/{id}/finalize` requires ≥1 recorded attendee (`409 NO_ATTENDEES`); `POST`/`DELETE /minutes/{id}/attendees` synchronize `assignedInAbsentia` in both directions for all ActionItems owned by that user in that draft.
  - Updated `docket-domain-model.md` and `docket-openapi.yaml`, and implemented identically in both **Docket — Azure** (`src/docket-azure`, +5 tests) and **Docket — Portable** (`src/docket-portable`, +1 test + ADR-010 assertions) to preserve two-stack parity.
- **`keeper-web` QA Fixes (`src/keeper-web/src/`):**
  - **Attendance, Date & Abandon Controls (`minutes.html`, `series.html`):** Clickable attendee/absent toggle pills on Draft meetings (`POST`/`DELETE /api/minutes/{id}/attendees`), Draft-only `✎ change date` button (`PATCH /api/minutes/{id}`), `Cancel / Abandon` labeling + displaying `abandonmentNote` in the abandoned banner, and clear `NO_ATTENDEES` finalization alerts.
  - **Timezones & Dates:** `attention.html` now sends `?today=<local YYYY-MM-DD>` to `/keeper/whats-new`; `series.html`, `minutes.html`, and `item.html` use timezone-safe calendar date parsing and strict calendar `YYYY-MM-DD` validation; Cancel on due-date prompt aborts item creation cleanly; non-current years are displayed on dates; past reminder dates are rejected.
  - **Reminders & Snooze:** `+1d`/`+3d` snooze counts from `max(today, current remindOn)` instead of today; marking an item Done auto-dismisses its active reminder and suppresses red overdue styling on completed items.
  - **Minutes & Series UX:** Separated `done` vs. `deferred` vs. `abandoned` counts (no longer counting deferred items as `resolved`); preserved expanded topics when adding/updating items; wired `next →` navigation; fixed abandoned banner copy; removed racy `setTimeout(loadAllMinutesCounts, 500)` and offline empty-state masking on `series.html`; wired `/app/series?new=1` from sidebar `+ New Series`; enabled `✓ done` (while hiding `defer`) on finalized items with plain-English error parsing.
  - **Reliability & Accessibility:** Added in-flight double-click guards on Add Note and Save Reminder, modal focus restoration, semantic `<h1>` titles on `minutes.html` and `item.html`, keyboard `Tab`/`Enter` row navigation, and touch-visible action controls (`@media (hover: none)` + `:focus-within`).
  - **Mobile Responsive Layout (`keeper-user.js` + all 5 pages):** Added a collapsible slide-out navigation drawer (`☰`) for viewports `<= 900px` (phones and portrait tablets), compact wrapping topbar/breadcrumbs, and wrapped flex/stacked cards across `attention.html`, `series.html`, `minutes.html`, `item.html`, and `review.html` so titles, names, and action buttons stay visible with zero horizontal overflow at `393px`, `402px`, `820px`, and `1280px`.
  - **In-Page Modals & Inline Due Date (`keeper-user.js` + all 5 pages):** Added shared accessible `KeeperUser.openDialog(...)` and replaced every remaining `window.prompt()` and `window.confirm()` across `series.html`, `minutes.html`, `item.html`, and `review.html`, plus replaced the inline due-date prompt in `minutes.html` with an `<input type="date">` beside `Add action item…` and added row-removal focus restoration in `attention.html`.
- **Appwalk Skill (`.agents/skills/appwalk/`) & Verification:**
  - Added reusable workspace skill with `SKILL.md`, 31-persona reference (`references/personas.md`), 7-persona `keeper-web` QA config (`examples/keeper-qa.config.yaml`), and Windows PowerShell runner (`scripts/run-keeper-appwalk.ps1`).
  - **Verification:** `docket-azure` **185/185**, `docket-portable` **13/13**, `keeper-portable` **18/18**, `stack-azure` **26/26**; full 7-persona Appwalk QA sweep (`noah`, `audrey`, `theo`, `tara`, `mia`, `kai`, `freddie` — 635 requests / 42 endpoints) passed with **0 confirmed problems**, **0 real bugs**, and **9 replay-confirmed Playwright tests**.
- **Blog & Community Drafts (`docs/03-blog-drafts/`):**
  - Added [post-08-persona-qa-with-appwalk.md](docs/03-blog-drafts/post-08-persona-qa-with-appwalk.md) and [ai-lounge-appwalk-qa.md](docs/03-blog-drafts/ai-lounge-appwalk-qa.md).

### Why
A 7-persona Appwalk QA run surfaced subtle real-world bugs (UTC/local date drift, backward snoozing, racy 500ms count loading, deferred-as-resolved counts, double-click duplicate notes, keyboard/touch gaps) and highlighted that locking `Open → Done` on finalized minutes conflated meeting-record immutability with task lifecycle.

---

## [2027-01-01] — Enterprise Consumption Architecture & Auto-Ontology Spike (`ADR-011`)

### What happened
- **Architecture Decision Record (`docs/02-architecture/`):**
  - Added [ADR-011: Enterprise Consumption Plane, Semantic Ontology Layer, and External References](docs/02-architecture/ADR-011-enterprise-consumption-and-semantic-ontology.md) (`Status: Proposed`) and updated [docs/02-architecture/README.md](docs/02-architecture/README.md).
  - Defined Docket's two-contract enterprise model: keeping [docket-openapi.yaml](docs/01-spec/docket-openapi.yaml) as the authoritative transactional plane (ADR-002/003/008) while introducing a read-only semantic ontology + MCP plane so downstream smart services (Copilot, change-management agents, PM status agents, QA validators) can compose dynamic queries without brittle per-use-case SQL views.
- **Live Spike Validation (external sandbox against unmodified `docket-portable` PostgreSQL schema):**
  - Ran NVIDIA Auto-Ontology with Anthropic `claude-sonnet-4-6` and local CPU ONNX embeddings (`BAAI/bge-small-en-v1.5`, 384-dim) across 4 enterprise scenarios (`Q1` QA JIRA agenda frequency, `Q2` Change Order `CHG-0412` justification, `Q3` project completion without carry-forward double-counting, `Q4` in-meeting Copilot critical + absent-assigned lookup) for \$2.52 total Anthropic spend (\$0 embeddings).
  - **Before vs. After Certification (zero DB views, zero schema changes):** Certifying Docket's general domain rules and one reusable ontology SQL attribute (`Authoritative Current Commitments`) fixed `Q3` (`33.3%` → exact `55.6%`) and `Q4` (eliminated unfinalized `Draft` double-count and false absent flag).
  - **Controlled A/B Test for Vendor-Agnostic `ExternalReference`:** Adding one shared `external_references(system, external_key, ...)` registry + typed junction tables (`topic_external_references`, `action_item_external_references`) and updating the ontology flipped `Q1` from `3` → exact `4` (`3` actively discussed, `1` skipped — including a renamed recurring topic) with zero per-vendor schema types.

### Why
Solving *"how does Docket serve the enterprise?"* before starting v2 schema changes gave empirical evidence for both the semantic ontology direction (replacing brittle SQL views and offshore-DBA bottlenecks) and the exact v2 schema requirements (`ExternalReference` + caller-scoped visibility/RLS).

### What comes next
- Package the clean v1 12-table certified Apache Ossie ontology (`docs/01-spec/docket-ontology.v1.ossie.yaml`) as a separable v1 deliverable alongside `docket-openapi.yaml`.
- Publish Blog Post 9 covering the enterprise consumption problem, the Auto-Ontology spike, and the `ExternalReference` A/B proof.
- Open a formal v2 Intent (`INT-005`) when ready to add `ExternalReference`, resolve ADR-005 engagement topology, and add caller-scoped analytical visibility across both stacks.




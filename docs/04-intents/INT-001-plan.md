# INT-001 Plan: Finish Goal Line 1 (Docket + Keeper Capture + keeper-web)

**Intent:** [INT-001-keeper-capture.md](INT-001-keeper-capture.md)  
**Status:** Complete (2026-12-26) — Phases 0–4 committed, live evals (`claude-sonnet-4-6`) and full-stack E2E walkthrough passed; ready to run via `.\start-dev.ps1` and [RUNNING.md](../../RUNNING.md)  
**Date:** 2026-12-25  
**Related ADRs:** [ADR-006](../02-architecture/ADR-006-open-items-non-recurring-topics-at-finalization.md) · [ADR-007](../02-architecture/ADR-007-user-lookup-and-source-action-item-id.md) · [ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md)

---

## Summary of Phases

| Phase | Target | Gate to exit |
|---|---|---|
| **0** | Docs, Intent, Plan, ADRs, Specs, README, `.gitignore` | Docs consistent; Jeff approves `INT-001-plan.md` |
| **1** | `src/docket-azure/` fixes + `GET /users` + carry-forward invariant | New regression tests added; `dotnet test` green |
| **2** | `src/keeper-portable/` extraction, staging, writer, evals | Eval suite green; unit tests green; restart-safe staging |
| **3** | `src/keeper-web/` review console + remaining CRUD | Full Meeting 1 → Meeting 2 walkthrough with zero `alert()` stubs |
| **4** | Wrap-up (`CHANGELOG.md`, Blog Post 4, push, decide `INT-002`) | Goal Line 1 complete & pushed |

---

## Phase 1 — Docket Fixes & Spec Alignment (`src/docket-azure/`)

### 1.1 Bug fixes
- **`MinutesEndpoints.cs` — `AddAttendee`:** Fix inverted check (`if (participant != null)` → `if (participant is null) throw new NotFoundException(...)` or domain error matching §6.1, plus reject `ParticipantRole.Informed` with `422`).
- **`ResourceEndpoints.cs` & `MinutesEndpoints.cs` — eager loading:** Add `.ThenInclude(n => n.Author)` on `ListTopics` and `LoadMinutesDetailAsync`.
- **`ExceptionHandlingMiddleware.cs` — JSON casing:** Change `UnresolvedDraftsException` payload keys to camelCase (`status`, `title`, `detail`, `unresolvedMinutes` or `extension` — match existing contract tests first!).
- **`ResourceEndpoints.cs` — `SourceActionItemId` validation & cycle guard:**
  - Verify referenced `SourceActionItemId` exists, belongs to the same series, and is not `item.Id`.
  - Scope `GetActionItemHistory` query to the same `SeriesId` (not the entire DB) and add a `visited` set to the backward `while` loop.

### 1.2 Authorization hardening
Add `EnsureParticipant` / `EnsureModerator` / `EnsureModeratorOrInvited` checks to:
- `ActionItemEndpoints.AppendNote` (reject `Informed` with `403`, per §10.1)
- `ActionItemEndpoints.ApplyLabel` / `RemoveLabel`
- `MinutesEndpoints.ListAttendees` / `AddAttendee` / `RemoveAttendee`
- `LabelEndpoints.DeleteLabel` (check authenticated participant/role policy as agreed; keep existing contract tests green)

### 1.3 Carry-forward invariant (ADR-006 amendment)
- **`ActionItemEndpoints.UpdateActionItem`:** When `status` transitions to `Deferred` and the parent `Topic.Type == TopicType.Adhoc`, promote `topic.Type = TopicType.Recurring` and ensure `topic.IsOpen = true` in the same `SaveChangesAsync`.
- **`MinutesEndpoints.FinalizeMinutes`:** Block any action item on a non-`Recurring` topic whose status is `Open` **or** `Deferred` (defense-in-depth invariant).

### 1.4 `GET /users` endpoint (ADR-007)
- **`UserEndpoints.cs`:** Add `GET /users` supporting optional `?email=` (case-insensitive normalized match) and `?q=` (substring match on display name or email). Return `UserResponse[]` ordered by `DisplayName`.

### 1.5 Tests
- Fix/expand `MinutesContractTests.cs` to add users as series participants before `AddAttendee`, and test non-participant rejection + `Informed` rejection.
- Add `UserContractTests.cs` tests for `GET /users`, `GET /users?email=`, `GET /users?q=`.
- Add `CarryForwardWorkflowTests.cs` / `StateMachineTests.cs` tests for:
  - Deferring an item on an `Adhoc` topic promotes the topic to `Recurring` and carries it forward on next `CreateMinutes`.
  - `FinalizeMinutes` blocks a `Deferred` item on an `Adhoc` topic (if somehow created/forced) with `409 UNRESOLVED_ITEMS`.
- Add tests for `SourceActionItemId` cross-series/cycle rejection, `AppendNote` auth (`Informed` → `403`), and note `Author` hydration.
- **Verify:** `dotnet test` passes 100%.

---

## Phase 2 — Keeper Capture Backend & Eval Set (`src/keeper-portable/`)

### 2.1 Packaging & config hygiene
- Update `requirements.txt`: add `flask>=3.0.0`, remove unused `uvicorn`.
- Update `docket.py`: read `DOCKET_SSL_VERIFY` env var (default `false` in dev, `true` in prod) instead of hardcoded `verify=False`.
- Update `docket.py`: change `create_topic` default `topic_type` from `"Discussion"` to `"Adhoc"`; add `list_users(email=None, q=None)` and `append_note(action_item_id, text)`; add `list_topics(minutes_id)`.

### 2.2 Stack-neutral prompt, schema & eval set
- Create `src/keeper-portable/prompts/` with versioned files:
  - `extract_commitments.v1.md` — enforces:
    - explicit `meeting_date` input for relative date anchoring
    - `TopicType` strictly `Adhoc` or `Recurring`
    - priority strictly `1` (Critical) – `5` (Minimal), default `3` (Medium)
    - `evidence_quote` verbatim from transcript for every extracted item
    - `owner_type`: `person` vs `role_or_unknown` (so `"Project Manager"` is flagged, not silently matched)
  - `extract_commitments.v1.schema.json` — JSON schema validating model output.
- Create `src/keeper-portable/evals/`:
  - `fixtures/bridge_meeting_1.txt` (the exact Feb 26, 2026 transcript) + `bridge_meeting_1.expected.json`
  - `fixtures/bridge_meeting_2.txt` (synthetic follow-up covering: 1 done, 1 deferred/carried forward, 1 new item, 1 absent owner) + `bridge_meeting_2.expected.json`
  - `fixtures/date_and_role_edge_cases.txt` + expected JSON
  - `run_evals.py` — scores extraction recall, precision, date resolution, topic type validity, priority range, role flagging, and quote grounding.

### 2.3 Persistent staging store (replaces `_pending` & write-before-confirm)
- Add `src/keeper-portable/src/keeper/staging.py` backed by SQLite (`keeper-staging.db`, gitignored):
  - Proposal states: `pending_review` → `committed` | `discarded`
  - Stores: `id`, `source_channel` (`slack` | `web`), `channel_ref`, `series_id` (nullable until picked), `meeting_date`, `raw_transcript`, `extraction_json`, `reconciliation_json`, `created_at`, `updated_at`, `committed_minutes_id`.
- Expose lightweight JSON API routes on Keeper (or shared HTTP endpoints consumed by `keeper-web` proxy) for:
  - `POST /proposals` (submit transcript, run extraction, persist proposal)
  - `GET /proposals` / `GET /proposals/{id}`
  - `PATCH /proposals/{id}` (reviewer edits series, meeting date, items, owner IDs, match actions)
  - `POST /proposals/{id}/commit` (writes confirmed items to Docket)
  - `POST /proposals/{id}/discard`

### 2.4 Slack channel adapter (`app.py`) — intake & status only (ADR-008)
- Remove auto-series creation when 0 active series exist and remove *"Create a new series"* option.
- On mention/file share: extract transcript, persist a `pending_review` proposal, and reply in thread with a summary count + **link to review and confirm in `keeper-web`** (`/app/review?id=<proposal_id>`).
- Remove the misleading `"React with ✅ to confirm"` text.
- On commit (triggered from `keeper-web`), optionally post a brief status update back to the originating Slack thread.

### 2.5 Commit writer (Docket public API only)
- Resolve/verify target `Draft` Minutes (create if none exists for that date, using `meeting_date` as `scheduledFor`; handle pre-creation gate cleanly if a prior Draft exists).
- For each confirmed item:
  - Reject commit if any confirmed item lacks a real `responsibleId` (never fall back to `DOCKET_STUB_USER_ID`).
  - If matched to an existing carried-forward Draft item: `PATCH` updates (due date / priority / title) + append `meeting`-phase provenance note — **no duplicate created**.
  - Otherwise: create topic (`Adhoc` or `Recurring`) if needed, create action item (let Docket derive or pass `assignedInAbsentia`), and append `meeting`-phase provenance note (`"Extracted from transcript (<date>): \"<evidence_quote>\""`).
- Record partial failures cleanly without corrupting committed state; allow safe retry.

### 2.6 Tests & eval gate
- Unit tests (`pytest`) for staging store persistence/restart recovery, schema validation, date anchoring, reconciliation matching, and commit writer (mocked Docket HTTP).
- Run `python evals/run_evals.py` and record results in commit/PR.

---

## Phase 3 — `keeper-web` Review Console & Remaining CRUD (`src/keeper-web/`)

### 3.1 Proxy support (`server/app.py` + `keeper_proxy.py`)
- Add `KEEPER_BASE_URL` env var and proxy `/keeper/*` → Keeper backend (so browser stays single-origin, mirroring `/api/*` → Docket).

### 3.2 New Review Console (`src/review.html` / `/app/review`)
- **Submit panel:** paste text or upload `.txt`/`.md`, enter/confirm meeting date, optionally pick target series, invoke extraction.
- **Pending proposals list:** shows Slack-submitted and web-submitted `pending_review` proposals.
- **Item review table:**
  - Verbatim evidence quote under each proposed commitment.
  - Inline edit: title, topic (`Adhoc` / `Recurring`), owner dropdown populated from `GET /users` (flags unresolved / role-only owners like `"Project Manager"` in amber/red — blocks Commit until resolved or rejected), due date (validated local date parsing), priority (`1–5`).
  - Reconciliation badge when a Draft Minutes has carried-forward items: reviewer picks *"Update existing"* or *"Create new"*.
  - Accept / Reject toggle per item.
- **Commit button:** disabled until series, meeting date, and all accepted item owners are valid; posts to Keeper commit endpoint and links straight to `/app/minutes?id=...`.

### 3.3 Real user resolution & remaining stubs
- Shared JS helper (or tiny `users.js` module) calling `GET /api/users` and caching `id → displayName` — replaces `'Dev User (Stub)'` in `minutes.html` and `item.html`.
- `series.html`: replace `alert()` stubs for `openSeries()`, *New series* modal (`POST /api/series`), and *New meeting* modal (`POST /api/minutes`, surfacing pre-creation gate errors cleanly).
- `minutes.html`: wire *Add topic* modal (`POST /api/minutes/{id}/topics`), topic context menu (toggle `Adhoc`/`Recurring`, toggle `Skipped`, close/reopen, delete), and inline Done / Defer (with note explaining *"Deferring promotes this Adhoc topic to Recurring"*) inside the `409 UNRESOLVED_ITEMS` finalization blocker dialog.
- `attention.html`: wire *Add note* modal (`POST /api/action-items/{id}/notes`).
- Single-item *Abandon* UX: remove misleading `alert()` stub — keep `Abandoned` system-set only (via abandoning Minutes or archiving Series), matching the domain model.

### 3.4 Walkthrough gate
- Clean end-to-end test using Meeting 1 → Finalize → Meeting 2 Draft (auto carry-forward by Docket) → Meeting 2 transcript via Slack or web → Review & confirm in `/app/review` → Verify lineage chain in `item.html` with zero manual Scalar edits and zero `alert()` stubs.

---

## Phase 4 — Wrap-Up (Goal Line 1 Complete)
- Update `CHANGELOG.md` with honest *what happened*, test/eval counts, and links.
- Decide whether `INT-002` (*"Keeper, what's up today?"* + reminders) is next before declaring Goal Line 1 shipped, or follows Blog Post 4.
- Draft Blog Post 4 covering the architecture shift, the `Adhoc → Recurring` invariant, the `AddAttendee` bug, and the clean Meeting 2 run.
- Push `a2a319e` and Goal Line 1 commits.

---

## Goal Line 2 (Next Major Effort — Separate Intent)
Build the second stack (`stack-azure` Keeper using C# / Teams / Microsoft Agent Framework per ADR-001/ADR-004, or a portable Docket) directly from the **same** `docket-openapi.yaml`, `INT-001`, versioned prompts, and `evals/` suite — proving stack independence empirically.

# INT-002 Plan: "What's New" — Personal Daily Start, Self-Reminders & Follow-Ups

**Intent:** [INT-002-whats-new.md](INT-002-whats-new.md)  
**Status:** Complete (2026-12-27) — Phases 1–4 implemented & verified (`dotnet test` 180/180, Keeper `unittest` 18/18, live full-stack E2E 35/35)  
**Date:** 2026-12-27  
**Related ADRs:** [ADR-002](../02-architecture/ADR-002-keeper-docket-split.md) · [ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md)

---

## Summary of Phases

| Phase | Target | Gate to exit |
|---|---|---|
| **1** | `src/docket-azure/` — Dev-only acting-user identity (`X-Dev-User-Id`) | Existing 176 + new tests green (`dotnet test`) |
| **2** | `src/keeper-portable/` — Personal SQLite tables + deterministic Briefing API + schema & tests | All unit & briefing tests green; restart-safe state; documented JSON contract |
| **3** | `src/keeper-web/` — Shared dev user switcher + evolved `/app/attention` ("What's New") + Watch/Remind controls on `/app/minutes` & `/app/item` | Zero `alert()` stubs; priority `1–5` fixed; live full-stack E2E walkthrough passing |
| **4** | Wrap-up (`CHANGELOG.md`, `README.md`, `RUNNING.md` updates, push) | Working tree clean, all test suites green, ready for Goal Line 2 |

---

## Phase 1 — Dev-Only Real Identity Support (`src/docket-azure/`)

No database schema changes and no new Docket endpoints (ADR-002).

### 1.1 `StubCurrentUserService` (`src/Docket.Api/Services/ICurrentUserService.cs` & `Program.cs`)
- Register `builder.Services.AddHttpContextAccessor();` in `Program.cs`.
- Update `StubCurrentUserService` to accept optional `IHttpContextAccessor?` and `IHostEnvironment?`:
  - In `Development` or `Testing` environments only, if the request includes header `X-Dev-User-Id` and it parses as a valid `Guid`, return that `Guid`.
  - Otherwise (missing header, malformed GUID, or non-dev environment), fall back to `StubUserId` (`00000000-0000-0000-0000-000000000001`).
  - Keep a parameterless default so existing unit tests remain unaffected.

### 1.2 Tests (`src/Docket.Tests/`)
- Add integration tests verifying:
  - Without `X-Dev-User-Id`, caller resolves to `StubUserId` (existing behavior unchanged).
  - With `X-Dev-User-Id: <otherUserId>`, `GET /users/{otherUserId}/open-items` returns `200` with that user's open items, while `GET /users/{stubUserId}/open-items` returns `403`.
  - `POST /action-items/{id}/notes` with `X-Dev-User-Id: <otherUserId>` stamps `AuthorId = otherUserId`.
  - Invalid/non-GUID `X-Dev-User-Id` safely falls back to `StubUserId`.
- **Gate:** `dotnet test` 100% green.

---

## Phase 2 — Deterministic Briefing Backend & Personal State (`src/keeper-portable/`)

### 2.1 Forward Acting-User Identity in `docket.py`
- Add optional `acting_user_id: str | None = None` parameter to read/write helpers in `src/keeper-portable/src/keeper/docket.py` (sending `X-Dev-User-Id` header when set).
- Add missing Docket public API wrappers needed for the briefing:
  - `get_open_items(user_id, *, series_id=None, project=None, acting_user_id=None)` → `GET /users/{userId}/open-items`
  - `get_action_item(action_item_id, *, acting_user_id=None)` → `GET /action-items/{actionItemId}`
  - `get_action_item_history(action_item_id, *, acting_user_id=None)` → `GET /action-items/{actionItemId}/history`

### 2.2 Persistent Personal State in `staging.py` (`keeper-staging.db`)
Add three lightweight tables alongside `proposals` (survives restarts; zero Docket schema changes):

1. **`user_briefing_state`**
   - `user_id TEXT PRIMARY KEY`
   - `last_checked_at TEXT` (ISO-8601 UTC timestamp, nullable before first ack)
   - `updated_at TEXT NOT NULL`
2. **`watched_items`**
   - `user_id TEXT NOT NULL`, `action_item_id TEXT NOT NULL` (`PRIMARY KEY (user_id, action_item_id)`)
   - `note TEXT` (optional personal reason, e.g. *"Needed before my print proof handoff"*)
   - `last_known_status TEXT` (captured when watched / refreshed to detect status changes)
   - `series_id TEXT`, `series_name TEXT`, `minutes_id TEXT`, `topic_title TEXT` (cached context for resilient display)
   - `created_at TEXT NOT NULL`
3. **`reminders`**
   - `id TEXT PRIMARY KEY` (UUID)
   - `user_id TEXT NOT NULL`
   - `action_item_id TEXT NOT NULL`
   - `remind_on TEXT NOT NULL` (`YYYY-MM-DD`, local date)
   - `note TEXT` (optional personal reminder note)
   - `status TEXT NOT NULL` (`active` | `dismissed`)
   - `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`

### 2.3 Deterministic Briefing Aggregator (`src/keeper-portable/src/keeper/briefing.py`)
Pure, testable module (`build_briefing(user_id, *, today, store, docket_client)`) that composes a stack-neutral JSON payload:

- **Input:** `user_id`, `today` (`YYYY-MM-DD`, defaults to server local date, injectable for deterministic tests & future agent calls).
- **Data gathered via Docket public API (acting as `user_id`):**
  - `GET /users/{user_id}/open-items` + `GET /users` (for real display names)
  - `GET /action-items/{id}` per open item to enrich with `sourceActionItemId` (carried-forward flag), `notes` (detect new notes + latest note preview), `labels`, and `updatedAt`
  - `GET /action-items/{id}` per watched item (gracefully flags `inaccessible: true` if 403/404 instead of crashing the briefing)
- **Data gathered from Keeper `StagingStore`:**
  - `user_briefing_state.last_checked_at`
  - `proposals` with `status = pending_review`
  - active `reminders` for `user_id`
  - `watched_items` for `user_id`
- **"What's New" delta rules (deterministic):**
  - Baseline cutoff: `last_checked_at` if set; on first visit (`last_checked_at is None`), treat items created within the last 7 days plus all `assignedInAbsentia` open items and all `pending_review` proposals as new.
  - Emits typed, structured `whatsNew` events (each with `kind`, `timestamp`, `itemId` or `proposalId`, `summary`, `detail`):
    - `assigned_in_absentia` — new open item assigned while user was absent
    - `new_assignment` — new open item created after cutoff
    - `carried_forward` — new open item with `sourceActionItemId != null` created after cutoff
    - `new_note` — note added after cutoff on one of the user's open items or watched items (authored by someone else, or any post-meeting note)
    - `watched_status_change` — watched item updated/resolved (e.g., `Open → Done` or `Deferred`) after cutoff
    - `pending_proposal` — transcript proposal staged after cutoff awaiting review
- **Urgency bucketing (strict local date math, zero UTC shift):**
  - `overdue` (`dueDate < today`)
  - `dueToday` (`dueDate == today`)
  - `dueThisWeek` (`today < dueDate <= today + 7d`)
  - `onTrack` (`dueDate > today + 7d`)
  - `noDate` (`dueDate is None`)
- **Output payload (`prompts/whats_new.v1.schema.json` — stack-neutral contract for Goal Line 2 & future agent layer):**
  - `schemaVersion: "1.0"`, `generatedAt`, `today`, `user` (`id`, `displayName`, `email`), `lastCheckedAt`
  - `summary`: `{ newCount, overdueCount, dueTodayCount, dueThisWeekCount, openCount, inAbsentiaCount, pendingProposalCount, dueReminderCount, watchedCount }`
  - `whatsNew`: ordered newest-first list of delta items
  - `reminders`: `{ dueNow: [...], upcoming: [...] }`
  - `pendingProposals`: `[...]` (with `id`, `meetingName`, `meetingDate`, `sourceChannel`, `itemCount`, `unresolvedOwnerCount`, `isNew`, `createdAt`)
  - `myItems`: `{ overdue, dueToday, dueThisWeek, onTrack, noDate }` (each enriched with `isNew`, `isCarriedForward`, `newNotesCount`, `latestNote`, `activeReminder`, `labels`)
  - `watching`: `[...]` (each with `actionItemId`, `title`, `status`, `ownerId`, `ownerName`, `dueDate`, `priority`, `seriesName`, `topicTitle`, `minutesId`, `watchNote`, `latestNote`, `hasUpdate`, `activeReminder`)

### 2.4 HTTP Endpoints (`src/keeper-portable/run.py`)
All endpoints read acting user from `X-Dev-User-Id` header (or `?userId=` query param, falling back to `DOCKET_STUB_USER_ID` / `00000000-...-0001`):
- `GET  /whats-new` — returns the deterministic briefing JSON (optional `?today=YYYY-MM-DD` for testing)
- `POST /whats-new/ack` — updates `last_checked_at = now()` for the user and returns `{ userId, lastCheckedAt }`
- `GET  /watches` — list watched items for the user
- `POST /watches` — watch an item `{ actionItemId, note?, seriesId?, seriesName?, minutesId?, topicTitle?, lastKnownStatus? }`
- `DELETE /watches/<action_item_id>` — unwatch an item
- `GET  /reminders` — list active reminders for the user
- `POST /reminders` — create/update a personal reminder `{ actionItemId, remindOn, note? }`
- `DELETE /reminders/<reminder_id>` — dismiss/clear a reminder

### 2.5 Tests (`src/keeper-portable/tests/`)
- Add comprehensive unit tests covering:
  - SQLite persistence & restart survival for `user_briefing_state`, `watched_items`, and `reminders`
  - Urgency bucketing (`overdue`, `dueToday`, `dueThisWeek`, `onTrack`, `noDate`) with fixed `today`
  - First-visit vs. post-ack delta detection (`assigned_in_absentia`, `carried_forward`, `new_note`, `watched_status_change`, `pending_proposal`)
  - Graceful degradation if a watched item returns `403`/`404`
  - Flask route tests for all `/whats-new*`, `/watches*`, `/reminders*` endpoints and JSON schema validation against `whats_new.v1.schema.json`
- **Gate:** `python -m unittest discover -s tests` 100% green.

---

## Phase 3 — `keeper-web` Daily Start UI, User Switcher & Watch/Remind Controls (`src/keeper-web/`)

### 3.1 Proxy Header Forwarding (`server/docket_proxy.py` & `server/keeper_proxy.py`)
- Forward `X-Dev-User-Id` from browser requests to both Docket (`/api/*`) and Keeper (`/keeper/*`).

### 3.2 Shared Identity Helper (`src/static/keeper-user.js`)
- Small, dependency-free script loaded by all 5 pages (`attention.html`, `series.html`, `minutes.html`, `item.html`, `review.html`):
  - Loads users from `GET /api/users`, persists selected `activeUserId` in `localStorage` (defaulting to `00000000-0000-0000-0000-000000000001` or first real user if chosen).
  - Renders a compact **"Acting as"** user selector in `.topbar-right` (with real initials avatar) and intercepts `/api/*` + `/keeper/*` `fetch()` calls to attach `X-Dev-User-Id`.
  - Fires a clean callback/reload when the user switches identities so every page immediately reflects that person's real commitments and permissions.
  - Also exposes shared `priorityMeta(p)` using Docket's true `1` (Critical) – `5` (Minimal) scale so priority labels are consistent across all pages.

### 3.3 Evolve `/app/attention` into "What's New" (Daily Start) (`src/attention.html`)
Keep the dark IBM Plex aesthetic and sidebar shell, upgrading `/app/attention` into the Daily Start workspace backed by `GET /keeper/whats-new`:
- **Header:** Title **"What's New"**, live date/clock, `"Last checked: <relative time>"`, **"✓ Mark caught up"** button (`POST /keeper/whats-new/ack`), and **↻ Refresh**.
- **Summary strip (5 compact cards or 4 + alert chips):** New since last check · Overdue · Due soon (today + 7d) · Pending reviews · Reminders due.
- **Section 1 — New Since Last Check** *(collapsible/auto-hidden when empty with clean "All caught up" state)*:
  - Highlights `assignedInAbsentia` items in amber/purple ("Assigned while you were out"), newly assigned/carried-forward items, new notes with snippet, status changes on watched items, and newly staged transcripts.
- **Section 2 — Personal Reminders Due** *(when any active reminders are due today or earlier, plus collapsible upcoming)*:
  - Shows reminder note, item title, and one-click **Dismiss** / **Snooze (+1d / +3d / custom date)** / **Open item**.
- **Section 3 — Pending Proposals Awaiting Review** *(when > 0)*:
  - Lists staged Slack/web transcripts with item count, unresolved-owner count, and direct **Review →** link (`/app/review?id=...`).
- **Section 4 — My Commitments** *(grouped: Overdue, Due Today, Due This Week, On Track, No Due Date)*:
  - Fixes priority badges to Docket's `1` (Critical) – `5` (Minimal) scale.
  - Shows `in absentia`, `carried forward`, `NEW`, and `🔔 reminder` chips inline, plus latest note preview when present.
  - Quick row actions: **✓ Done**, **Defer**, **✎ Note**, **🔔 Remind me** (inline date + optional note popover), plus right-click context menu.
- **Section 5 — Following Up On (Watched Items)**:
  - Shows items owned by others that I explicitly watched: owner's real name, current status badge (`Open`/`Deferred`/`Done`), due date, my watch note, latest note preview, **🔔 Remind me**, and **Unwatch**.

### 3.4 Watch & Self-Reminder Controls on `/app/minutes` and `/app/item`
- **`item.html`:**
  - Add **"☆ Watch / ★ Watching"** toggle button in `.item-actions` (persists to `/keeper/watches`, with optional short follow-up note prompt).
  - Add **"🔔 Remind me"** button/popover (sets/clears personal reminder on `/keeper/reminders`).
  - Wire shared `keeper-user.js` so topbar shows active user and `Add note` posts under the real active user.
- **`minutes.html`:**
  - Add quick Watch toggle (`☆` / `★`) on action item rows and in the item context menu.
  - Wire shared `keeper-user.js` (and default new inline action item owner to the active user or picked participant).
- **`series.html` & `review.html`:**
  - Wire shared `keeper-user.js` + rename sidebar nav link from `My Attention` → `What's New` consistently across all 5 pages.

### 3.5 Verification Gate
- Static check: zero `alert()` stubs on new workflows; zero hardcoded `USER_ID` overrides left behind; `1–5` priority scale verified across `attention.html`, `minutes.html`, `item.html`, `review.html`.
- Live full-stack E2E test (`keeper-web :3001` → `Keeper :3000` → `Docket :57526`) switching between real users (e.g., **Jeff** & **Priya**):
  - Verify Priya sees her `assignedInAbsentia` commitment as **NEW** in What's New.
  - Verify **Mark caught up** clears `newCount` to `0`, and adding a `post-meeting` note from another user re-triggers `new_note` in Priya's What's New.
  - Verify Jeff watches Priya's item from `/app/item`, sees it in his *"Following Up On"* section, sets a personal reminder due today, sees it in *Reminders Due*, and sees a `watched_status_change` when Priya updates it.
  - Verify pending proposals appear in What's New and link cleanly to `/app/review?id=...`.
  - Verify restart persistence of watermark, watches, and reminders.

---

## Phase 4 — Wrap-Up & Record
- Update `docs/04-intents/INT-002-whats-new.md` status to `Done` and check off acceptance criteria with actual test counts.
- Update `docs/04-intents/INT-002-plan.md` status to `Complete`.
- Update `CHANGELOG.md`, `README.md`, and `RUNNING.md` (documenting the topbar dev user switcher and What's New workflow).
- Re-run all test suites (`dotnet test` + Keeper `unittest` + live E2E), commit, and push cleanly.

# INT-002: "What's New" — Personal Daily Briefing & Self-Follow-Up

**Status:** Done (2026-12-27 — 180 Docket tests, 18 Keeper tests, and 35/35 live full-stack E2E checks passing)
**Originator:** Jeff Griffith
**Drafted:** 2026-12-27; **Decisions locked:** 2026-12-27
**Goal Line:** Goal Line 1 — complete the core personal briefing feature set on the primary stack (`docket-azure` + `keeper-portable` + `keeper-web`) with a clean, deterministic, stack-neutral contract before Goal Line 2 (second stack).

> **Related docs:** [INT-002-plan.md](INT-002-plan.md) · [INT-001-keeper-capture.md](INT-001-keeper-capture.md) · [ADR-002](../02-architecture/ADR-002-keeper-docket-split.md) · [ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md) · [docket-feature-spec.md](../01-spec/docket-feature-spec.md) (§14)

---

## 1. Problem

With `INT-001` complete, Keeper reliably captures meeting commitments into Docket after human review. Once commitments are in Docket, however, the Keeper user still faces the day-to-day question:

> *"What's new since I last looked, what needs my attention today, and what am I waiting on or supposed to follow up on so my own work doesn't slip?"*

Today `keeper-web`'s `/app/attention` page only renders a flat list of `GET /users/{id}/open-items` for the hardcoded dev stub user:
- It cannot tell the user what actually **changed** since their last visit (newly assigned items, `assignedInAbsentia` assignments from meetings they missed, newly carried-forward items, or new notes added to their items).
- It does not surface **staged proposals awaiting review** from `/app/review`.
- It has no concept of **personal self-reminders** or **watched dependencies** (e.g., *"I need to follow up on status of item X that Joe is working on so I can do my job"*).
- It is coupled directly to a single Docket call in browser JS rather than a structured Keeper briefing endpoint that future agentic workflows (Slack/Teams `"@Keeper what's up today?"`, LLM synthesis) and Goal Line 2 can reuse.

## 2. Current state & gaps

| Area | Exists today | Gap for "What's New" |
|---|---|---|
| Personal open items | `GET /users/{userId}/open-items` in Docket + `/app/attention` in `keeper-web` | No "new since last check" delta, no carry-forward or recent-note signals, no personal reminders |
| Priority rendering in `/app/attention` | `priorityLabel()` uses old inverted `{4:'CRIT', 3:'HIGH', 2:'MED', 1:'LOW'}` | Contradicts Docket's `1` (Critical) – `5` (Minimal) scale fixed in `INT-001` |
| Pending review proposals | `GET /keeper/proposals?status=pending_review` | Only visible if user navigates to `/app/review`; not surfaced in the daily briefing |
| Personal follow-ups / dependencies | None | No way for a user to watch another participant's item they depend on, or set a personal reminder/follow-up date for themselves |
| Structured briefing contract | None | Browser fetches raw Docket endpoints directly; no deterministic Keeper briefing API for future agentic features or Goal Line 2 |
| Local dev user context | `StubCurrentUserService` & `attention.html` hardcode `00000000-...-0001` (`Dev User (Stub)`) | Cannot view "What's New" as a real participant (e.g., Jeff, Priya, Marcus) from imported transcripts without dev-mode acting-user support |

## 3. Desired outcome

1. **Deterministic Keeper Briefing API (`keeper-portable`)**
   - Expose a clean, stack-neutral, purely deterministic JSON endpoint (e.g., `GET /whats-new` or `GET /briefing`) backed by Docket's public REST API (ADR-002) and Keeper's local SQLite state (`keeper-staging.db`).
   - Zero LLM calls in `INT-002`: fast, exact, unit-testable, and designed as the structured data foundation that future agentic capabilities (Slack/Teams conversational briefings, LLM summaries) and Goal Line 2 will consume directly.
2. **Personal Briefing ("For Me") in `keeper-web`**
   - Evolve `/app/attention` into the **"What's New" (Daily Start)** home screen that answers, for the active Keeper user:
     - **New since last check** — newly assigned items (with `assignedInAbsentia` highlighted prominently), newly carried-forward items, items with new notes since last check, and newly staged proposals awaiting review — backed by a persistent per-user watermark (`Mark caught up`).
     - **Needs attention now** — overdue, due today, and due this week (using Docket's true `1`–`5` priority scale).
     - **Pending proposals to review** — count + deep links into `/app/review?id=...` so Slack/web transcripts never sit unnoticed.
     - **Personal self-reminders** — lightweight, personal-only reminder date/note on any item (*"remind me on Thursday to check on this"* / snooze), surfaced in the briefing when due. Strictly for **me** — never sends nudges to other people.
     - **Items I'm following up on (dependencies)** — ability to bookmark/watch specific items owned by another participant in series I participate in (e.g., *"follow up on Joe's item X"*), showing their current status, due date, and latest note so I can stay on top of my own work.
3. **Quick personal actions without leaving the briefing**
   - Mark my item done, defer it, append a `post-meeting` note, set/clear a personal reminder, watch/unwatch a dependency item, or jump straight to the item detail, parent meeting minutes, or review console.
4. **No Docket schema bloat**
   - Keeper-owned personal state (last-seen watermark, personal reminders, watched item IDs) lives in Keeper's SQLite store (`keeper-staging.db`), not in Docket (ADR-002).

## 4. Acceptance criteria

- [x] A deterministic Keeper briefing API endpoint (`GET /whats-new`) returns a documented, schema-tested JSON payload (`prompts/whats_new.v1.schema.json`) containing: summary counts, `newSinceLastCheck` (`whatsNew`) events, urgency-grouped open items (`overdue`, `dueToday`, `dueThisWeek`, `onTrack`, `noDate`), `assignedInAbsentia` highlights, `pendingProposals`, due/upcoming personal reminders, and watched follow-up items.
- [x] Keeper persists per-user `lastCheckedAt` watermark, personal self-reminders, and watched item IDs in SQLite (`keeper-staging.db`), surviving process restarts (covered by `test_personal_state_persists_across_store_restart`).
- [x] `keeper-web` evolves `/app/attention` into the "What's New" Daily Start view in the dark IBM Plex theme with working quick actions (mark done, defer, inline add-note modal, inline personal reminder modal, watch/unwatch, mark caught up) and Watch/Remind controls on `/app/item` and `/app/minutes`.
- [x] Leftover inverted priority mapping in `attention.html`, `item.html`, and `minutes.html` is fixed to Docket's `1` (Critical) – `5` (Minimal) scale via shared `static/keeper-user.js`.
- [x] Keeper uses Docket's public REST API only (no Keeper-specific Docket endpoints; ADR-002).
- [x] Unit tests cover briefing classification, timezone-safe date math, .NET 7-digit ISO timestamp parsing, "since last check" delta detection, self-reminders, watched items, restart persistence, graceful 403 degradation, and API routes (**18/18** Keeper `unittest` passing).
- [x] Dev-only `X-Dev-User-Id` acting-user support added to `StubCurrentUserService` (in `Development`/`Testing` only) with regression tests; `dotnet test` **180/180** green.
- [x] Live full-stack E2E verification (`keeper-web` → `Keeper` → `Docket`) passed **35/35** checks switching between real users (*Jeff Griffith* & *Priya Patel*).

## 5. Affected systems

- `docs/04-intents/` — `INT-002-whats-new.md` and `INT-002-plan.md`
- `src/keeper-portable/` — Briefing aggregator module, SQLite tables for personal state (watermark, self-reminders, watched items), HTTP endpoints, unit tests, and stack-neutral response schema/fixtures
- `src/keeper-web/` — "What's New" / upgraded Attention UI, watch toggle on item/minutes views, priority scale fix
- `src/docket-azure/` — *No schema or domain changes.* Dev-only `X-Dev-User-Id` acting-user support in `StubCurrentUserService` (so local testing works with real Docket user identities) + regression tests.

## 6. Constraints

- **Docket stays clean (ADR-002):** No Keeper-specific endpoints or personal UI-state tables in Docket.
- **Deterministic first:** No LLM dependency for `INT-002`; keep the briefing payload contract stack-neutral so both future agentic features and Goal Line 2 can consume/implement it identically.
- **`keeper-web` only for now:** No Slack briefing commands or scheduled Slack digests in `INT-002` (those layer cleanly on top of this API later).
- **Personal scope only:** Reminders and follow-ups are for *me*; no automated nudges to direct reports or other participants.

## 7. Out of scope (for INT-002)

- Slack / Teams `"@Keeper what's up today?"` commands and scheduled channel digests (future layer on top of this API).
- LLM-generated prose summaries or conversational Q&A (future agentic layer).
- Automated nudges/emails to other users or PM team-management dashboards.
- Real JWT/OAuth authentication (beyond optional dev-mode user switching for testing).
- ADR-005 v2 cross-series `Engagement` schema or Jira/backlog integration.

## 8. Resolved decisions (2026-12-27)

1. **Navigation — evolve `/app/attention` as the Daily Start page:** Upgrade `/app/attention` into **"What's New"** (the Daily Start home screen) rather than splitting across two overlapping personal lists.
2. **Real user identities in local dev:** Enable `StubCurrentUserService` (in `Development`/`Testing` only) to honor an optional `X-Dev-User-Id` header (falling back to `StubUserId`), and add a shared topbar user switcher in `keeper-web` backed by `GET /api/users` so all pages work as real Docket users (e.g., Jeff, Priya, Marcus). Production auth remains unchanged (JWT swap later).
3. **Explicit "Watch / Follow up" for dependencies:** Add an explicit **Watch / Follow up** toggle on items in `/app/minutes` and `/app/item` (and unwatch from there or from What's New). Do **not** auto-include other users' items — keeps the Daily Start page quiet and focused on *my* work.
4. **Deterministic first, `keeper-web` first:** Build a purely deterministic, stack-neutral Keeper briefing API and `keeper-web` experience first so future agentic features (Slack/Teams briefings, LLM summaries) and Goal Line 2 consume the exact same contract.
5. **Personal self-reminders only:** Reminders are strictly for the active user to stay on top of their own work — never automated nudges to other people.

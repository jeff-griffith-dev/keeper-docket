# The Wiring Story: Turning a Prototype Back Into a System

*Post 4 of the Keeper/Docket series — reviving dead open source with modern AI tools*

---

I put this project down for almost a year. When I opened it back up in December, I didn't remember where I'd left off — only that it had stalled somewhere in the middle of carry-forward testing and felt frustrating to pick back up.

The repo itself looked healthy on the surface. Docket had 167 passing .NET tests. Keeper had run against a real Slack transcript in under an hour back in February. Four web pages were wired up to live data.

Yet every time I tried to use it, something broke in a slightly different way.

## The Root Cause Was Obvious Once I Looked

Doing a full audit before touching any code surfaced the real problem in about five minutes:

**Docket had a spec. Keeper didn't.**

Docket had been built from an OpenAPI contract, a domain model, and Architecture Decision Records. Keeper — built fast during a pivot from Azure to Python/Slack — had made up its own behavior as it went, and kept colliding with Docket's rules.

Every item in the "why did this stall?" list traced straight back to that split:

- **Owner resolution:** Docket expects a real user ID. Keeper dropped the name Claude extracted and assigned every item to `DOCKET_STUB_USER_ID`.
- **Meeting dates:** Keeper sent `now()` as `scheduledFor` and never passed the meeting date into the prompt. Phrases like *"end of month"*, *"Friday"*, and *"next week"* had nothing to anchor to.
- **Topic types:** Docket's enum is `Adhoc` or `Recurring`. Keeper's prompt asked for `Recurring` or `Discussion` — and Docket silently coerced unknown values to `Adhoc`.
- **Priority scale:** Docket uses `1` (Critical) to `5` (Minimal), default `3`. Keeper's prompt used `1` (Low) to `4` (Critical), default `2` — completely inverted.
- **Write before confirm:** Keeper wrote directly to Docket first, then posted *"React with ✅ to confirm or ✏️ to edit"* — with no reaction handler behind it.
- **Ephemeral state:** Multi-series replies sat in an in-memory `_pending` dictionary, wiped on every restart.
- **Zero tests, zero evals:** Docket had 167 tests. Keeper had none. Every tweak was checked by hand.

That wasn't a string of bad luck. That's what happens when one half of a system is specified and the other half is improvised.

## The Bug That Hid Behind Passing Tests

Auditing Docket alongside Keeper turned up something I didn't expect to find in a green test suite.

In `MinutesEndpoints.cs`, `AddAttendee` had an inverted guard:

```csharp
var participant = minutes.Series!.Participants
    .FirstOrDefault(p => p.UserId == request.UserId);

if (participant != null)
    throw new DuplicateAttendeeException(request.UserId, minutesId);
```

If you tried to record attendance for an **actual series participant**, Docket rejected it with `409 Conflict`. A random user who wasn't even in the series sailed right through with `201 Created`.

Why hadn't 167 tests caught it? Because the test helper `CreateUserAsync()` created a user without adding them to the series. The contract test only passed because both the code and the test made the same wrong assumption.

Alongside that, the audit caught missing authorization checks on notes, labels, and attendees; missing `.ThenInclude(n => n.Author)` eager loads; an unvalidated `sourceActionItemId` with no cycle guard in history traversal; and a single exception payload serializing PascalCase while every other error returned camelCase.

Green tests are only as honest as the assumptions they encode.

## Closing the "Disappearing Item" Hole

The biggest design knot in the February code was carry-forward.

Docket's `CreateMinutes` carried forward open items on **Recurring** topics automatically. Meanwhile, `FinalizeMinutes` blocked `Open` items on non-recurring topics — **but let `Deferred` items on `Adhoc` topics slip right through**. When the next meeting was created, those items didn't carry forward. They just vanished.

In February, Keeper had tried to patch around that hole with a word-overlap matcher (`_match_deferred_item`) linking new items to old deferred ones by fuzzy keyword overlap. It was brittle, undocumented, and never proved cleanly end to end.

Re-reading my own feature spec resolved it immediately:

- An `Adhoc` topic is for items discovered **and cleared before the next meeting**.
- If an item on an `Adhoc` topic can't be resolved in that meeting and needs to come back on the next agenda, **the topic becomes `Recurring`**.
- **Invariant (amended [ADR-006](../02-architecture/ADR-006-open-items-non-recurring-topics-at-finalization.md)):** no non-terminal item added to Docket may ever disappear.

Two small changes closed the entire gap:

1. Transitioning an item to `Deferred` on an `Adhoc` topic automatically promotes that topic to `Recurring` (`isOpen = true`).
2. `FinalizeMinutes` blocks **both** `Open` and `Deferred` items on non-`Recurring` topics with `409 UNRESOLVED_ITEMS`.

Docket now owns 100% of carry-forward mechanically. Keeper's matcher stopped trying to fake carry-forward and became what it should have been all along: a **suggestion** during human review so a new transcript updates an already-carried-forward item instead of creating a duplicate.

## Drawing the Real Boundary (ADR-008)

One other question cleared the fog immediately: *where should review and confirmation happen?*

The answer wasn't "Slack buttons" versus "web page." It was simpler:

> **Slack, Teams, and Outlook are channels — sources of information and status. Everything must be reviewed and confirmed in Keeper before it hits Docket.**

That produced a clean three-layer split ([ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md)):

- **Channels (Slack today):** accept transcripts (`@Keeper` mention or `.txt`/`.md` file via `POST /slack/events`), post a summary, and link to Keeper. Never auto-create a series. Never write to Docket.
- **Keeper (`keeper-portable` + `keeper-web` `/app/review`):** persists extracted proposals in SQLite (`keeper-staging.db`) so restarts don't lose work; displays verbatim evidence quotes; flags role-only owners like `"Project Manager"`; resolves real users via `GET /users` ([ADR-007](../02-architecture/ADR-007-user-lookup-and-source-action-item-id.md)); offers carried-forward reconciliation; and writes **only on explicit confirmation**.
- **Docket:** stays the stack-neutral commitment record.

## What Running Live Evals (and Actually Clicking the UI) Caught

Unit tests and mocks are great, right up until reality hits them.

The moment I ran the new live extraction eval suite (`src/keeper-portable/evals/run_evals.py`), it failed immediately with a `404` — `claude-sonnet-4-20250514` had been retired six months earlier on `2026-06-15`. One env/default update to **`claude-sonnet-4-6`** later, all three fixtures ran cleanly:

| Fixture | Recall | Precision | Owners | Owner Types | Dates | Grounded Quotes |
|---|---|---|---|---|---|---|
| `bridge_meeting_1` | `1.0` | `1.0` | `4/4` | `4/4` (`Project Manager` flagged) | `4/4` | `4/4` |
| `date_and_role_edge_cases` | `1.0` | `1.0` | `1/1` | `1/1` | `1/1` (`tomorrow` → `2026-04-30`) | `1/1` |
| `bridge_meeting_2` | `1.0` | `0.5` | `2/2` | `2/2` | `2/2` | `4/4` |

*(The `0.5` precision on `bridge_meeting_2` is actually revealing: the model also captured the two status updates on carried-forward Meeting 1 items — which makes reconciliation during human review genuinely useful rather than optional.)*

Then actually clicking through `http://127.0.0.1:3001/app/review` caught two UX bugs no automated test would have noticed:

1. Clicking **Extract & Stage Proposal** left a stale red error banner sitting on screen while Claude ran for a few seconds, making it look like the button did nothing.
2. When commit was blocked because `"1 accepted item(s) still need a real Docket user"`, the offending card was scrolled below the fold with no way to see which item it was.

Fixing both took minutes: clearing stale errors on input, showing an immediate progress banner + spinner, and turning the error banner into clickable jump links that scroll to, flash, and focus each offending item's owner dropdown.

## The Evidence

As of `5055649` on `main`:

- **Goal Line 1 vs. Goal Line 2:** locked to finishing **one working, tested stack first**, with stack-neutral specs, prompts, and evals so the second stack can actually prove the thesis (*determine the problem first, pick the tools second*).
- **Docket (`src/docket-azure`):** **176/176** tests passing (up from 167), including `GET /users`, fixed `AddAttendee`, `Adhoc → Recurring` promotion, cycle guards, and camelCase error payloads.
- **Keeper (`src/keeper-portable`):** **12/12** unit tests passing, versioned prompt/schema (`extract_commitments.v1`), persistent SQLite staging, live eval suite passing, and live Slack + ngrok intake on port `3000` verified.
- **`keeper-web` (`src/keeper-web`):** `/app/review` console built, all `alert()` stubs and `'Dev User (Stub)'` placeholders replaced with real API calls.
- **Full-stack live E2E test (`keeper-web` → `Keeper` → `Docket`):** **all 44 checks passed** — Meeting 1 → `409` finalize gate → `Done` + `Defer` auto-promotion → Meeting 2 auto-carry-forward → `update_existing` reconciliation with zero duplicates → `assignedInAbsentia = true` → 2-node lineage chain verified via `GET /action-items/{id}/history` with zero manual Scalar edits.
- **Run it yourself:** `.\start-dev.ps1` with full setup, Scalar explorer guide (`https://localhost:57526/scalar/v1`), and Slack Events API documentation (`src/keeper-portable/SLACK.md`).

The workflow lesson from this pass is simple: **intent → plan → ADRs → tests/evals → live click-through**. Every shortcut I skipped in February came back with interest in December. Writing the missing half of the spec turned a stalled prototype back into software I can actually run.

---

*Next: [Post 5 — When a Clean v2 Diagram Hits Real Agency Delivery]*

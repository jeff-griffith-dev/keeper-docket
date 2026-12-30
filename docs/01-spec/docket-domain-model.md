# Docket Domain Model

**Version:** 0.1.0  
**Status:** Draft  
**Last Updated:** 2026-02-24  
**Source of Truth:** This document. The OpenAPI spec is derived from it, not the reverse.

---

## Purpose

This document defines the entities, relationships, constraints, and state machines
that govern the Docket data model. Both the Azure stack (.NET/Azure SQL) and the
Portable stack (Python/PostgreSQL) implement this model. Deviations between stacks
are bugs, not features.

Every decision here traces to either observed 4Minitz behavior (documented in
`/docs/00-archaeology/README.md`) or an explicit design choice recorded below.
Nothing is arbitrary.

---

## Entity Overview

```
User
└── SeriesParticipant ──────────────────────────┐
                                                 │
MeetingSeries (status: active | archived)        │
├── SeriesParticipant[] (role: moderator |        │
│                        invited | informed) ────┘
└── Minutes (status: draft | finalized)
    ├── previousMinutesId → Minutes (linked list)
    └── Topic (type: recurring | adhoc)
        ├── InfoItem[]
        └── ActionItem[]
            ├── responsibleId → User
            ├── ActionItemNote[]
            └── ActionItemLabel[] → Label
```

---

## Entities

---

### User

The identity record for anyone who interacts with Docket. In the initial version,
Docket manages its own user table. Federation (LDAP, Azure AD, OAuth) is a
future concern but the schema must not preclude it.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `email` | VARCHAR(255) | UNIQUE NOT NULL | Primary identifier for notifications |
| `displayName` | VARCHAR(255) | NOT NULL | Shown in UI and emails |
| `externalId` | VARCHAR(255) | NULLABLE, UNIQUE | Reserved for future federation |
| `createdAt` | TIMESTAMP | NOT NULL | |
| `updatedAt` | TIMESTAMP | NOT NULL | |

**Design note:** No `role` column at the User level. Authorization is contextual —
a user's permissions are determined by their `SeriesParticipant` role within a given
MeetingSeries, not by a global role. A moderator in one series is just an invited
participant in another.

---

### MeetingSeries

The top-level container. Represents an ongoing engagement, project, or recurring
meeting program. A Professional Services engagement maps to one MeetingSeries.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `name` | VARCHAR(255) | NOT NULL | e.g. "UX Team Review" |
| `project` | VARCHAR(255) | NULLABLE | Grouping label, not a foreign key |
| `status` | ENUM | NOT NULL, DEFAULT `active` | `active` or `archived` |
| `externalCalendarId` | VARCHAR(500) | NULLABLE | Outlook/Google Calendar series ID |
| `createdBy` | UUID | FK → User NOT NULL | Series moderator (initial) |
| `createdAt` | TIMESTAMP | NOT NULL | |
| `updatedAt` | TIMESTAMP | NOT NULL | |

**Status state machine:**

```
active ──► archived
```

Transition to `archived` is one-way. An archived series is read-only: no new Minutes
can be created, no existing records can be edited. The series and all its history
remain queryable indefinitely.

**Design note:** `project` is a plain string tag in v1, not a foreign key to a Project entity. It serves as both a display grouping and the migration path to a future `Engagement` entity: when engagement-level grouping is introduced in v2, series with matching `project` strings can be grouped without a schema redesign. See ADR-005.

**Design note:** `externalCalendarId` stores the Outlook or Google Calendar series ID for the corresponding calendar event. Unused in v1 beyond storage. In v2, Keeper will use this field to propose engagement groupings based on shared organizers and overlapping participants. See ADR-005.

**Design note:** A `MeetingSeries` maps to a single calendar series — the unit attached to a recurring Outlook or Google Calendar event. A Professional Services engagement typically involves multiple parallel series. Engagement-level grouping across series is deferred to v2. See ADR-005.

**4Minitz gap addressed:** 4Minitz had no archive state. Docket adds it explicitly
so completed engagements can be retired without deletion.

---

### SeriesParticipant

The join entity between User and MeetingSeries, carrying the participant's role.
This is not a simple many-to-many — the role column carries behavioral constraints
that affect the entire system.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `seriesId` | UUID | FK → MeetingSeries NOT NULL | |
| `userId` | UUID | FK → User NOT NULL | |
| `role` | ENUM | NOT NULL | `moderator`, `invited`, `informed` |
| `addedAt` | TIMESTAMP | NOT NULL | |

**Unique constraint:** `(seriesId, userId)` — a user can hold only one role per series.

**Role semantics:**

| Role | Can create Minutes | Can add Topics/Items | Can own ActionItems | Receives emails |
|---|---|---|---|---|
| `moderator` | Yes | Yes | Yes | Yes |
| `invited` | No | Yes | Yes | Yes |
| `informed` | No | No | No | Yes (minutes only) |

**Constraint:** There must be exactly one `moderator` per MeetingSeries at all times.
Moderator transfer is allowed but the series cannot exist without one.

**ActionItem owner constraint:** `ActionItem.responsibleId` must reference a User
whose `SeriesParticipant.role` for the parent series is `moderator` or `invited`.
An `informed` participant cannot own an action item. This is enforced at the
application layer, not via a database constraint, because the relationship path
is too indirect for a simple FK check.

---

### Minutes

One instance of a meeting within a MeetingSeries. Corresponds to a single meeting
on a single date.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `seriesId` | UUID | FK → MeetingSeries NOT NULL | |
| `previousMinutesId` | UUID | FK → Minutes NULLABLE | Explicit linked list |
| `scheduledFor` | TIMESTAMP | NOT NULL | The meeting date/time |
| `status` | ENUM | NOT NULL, DEFAULT `draft` | `draft`, `finalized`, or `abandoned` |
| `version` | INTEGER | NOT NULL, DEFAULT 0 | Incremented on finalization |
| `finalizedAt` | TIMESTAMP | NULLABLE | Set on finalization |
| `finalizedBy` | UUID | FK → User NULLABLE | |
| `abandonedAt` | TIMESTAMP | NULLABLE | Set on abandonment |
| `abandonedBy` | UUID | FK → User NULLABLE | |
| `abandonmentNote` | TEXT | NULLABLE | Required when abandoning — the reason on record |
| `globalNote` | TEXT | NULLABLE | Pinnable note; propagates to next Minutes if pinned |
| `globalNotePinned` | BOOLEAN | NOT NULL, DEFAULT false | |
| `createdAt` | TIMESTAMP | NOT NULL | |
| `updatedAt` | TIMESTAMP | NOT NULL | |

**Status state machine:**

```
draft ──► finalized
draft ──► abandoned  (moderator-initiated, requires abandonmentNote, permanent)
```

Both `finalized` and `abandoned` are terminal. A Minutes record is never deleted —
its existence tells a story even if that story is "this meeting was forgotten."

Finalization is irreversible. A finalized Minutes record locks the meeting
structure and **commitment definitions** — no edits to child Topics, InfoItems,
or ActionItem definitions (`title`, `dueDate`, `priority`, `isRecurring`,
`sourceActionItemId`, or `defer`/`reopen`) are permitted after finalization.
Two post-meeting progress operations remain permitted on a finalized Minutes
record because task execution lives between meetings (see ADR-009):
- Appending `post-meeting` `ActionItemNote` entries.
- Marking an `open` `ActionItem` as `done` (status-only transition).

Immutability is enforced at the application layer.

**Abandonment:** A draft Minutes is abandoned when the moderator explicitly
acknowledges that it will never be finalized — the meeting was cancelled, created
in error, or simply never followed up on. Abandonment requires a free-text
`abandonmentNote`. Silence is not permitted: the reason must be on record.

When a Minutes is abandoned, all `open` and `deferred` ActionItems beneath it
are automatically set to `abandoned` by the system. These items are terminal —
they cannot be reopened, updated, or reassigned. They exist as a permanent record
of commitments that were made but never acted upon. If the underlying work still
needs to happen, a new ActionItem must be created in a future Minutes, with
`sourceActionItemId` pointing back to the abandoned item to preserve the lineage.

**Pre-creation gate:** Before a new Minutes can be created for a series, the system
traverses the full linked-list chain backwards from the current tail and checks for
any nodes with `status = draft`. If any unresolved drafts are found anywhere in the
chain, the creation is blocked with error code `UNRESOLVED_DRAFTS_EXIST`. The error
response includes the IDs and scheduled dates of all orphaned drafts. The moderator
must finalize or abandon every one of them before new Minutes can be created.

This gate prevents orphaned draft records from accumulating silently and ensures
the chain of custody is complete at every node.

**Linked list:** `previousMinutesId` is a self-referencing foreign key forming an
explicit chain. The chain is traversed (not date-filtered) when returning history.
There is no guarantee that Minutes dates are contiguous — meetings are cancelled,
rescheduled, or abandoned. The explicit link is the authoritative chain of custody.

**Version:** Starts at 0 (draft). Set to 1 on first finalization. The finalization
dialog in 4Minitz showed `V1` — this is that field. Reserved for potential
re-finalization workflows in future versions.

**globalNote / globalNotePinned:** A free-text note field at the meeting level.
If pinned, the text is copied to the next Minutes' `globalNote` on creation.
Unpinned notes stay with the Minutes they were written on.

**Absent participants:** Minutes does not have an `absentees` column. Absence is
derived: a User who is an `invited` or `moderator` SeriesParticipant but not listed
in a `MinutesAttendee` record for this Minutes instance is considered absent.
Because draft Minutes are created before the meeting as an agenda (matching 4Minitz),
every expected participant starts absent until attendance is recorded.

**Minimum-attendee finalization gate (ADR-010):** A Minutes record cannot be
finalized with zero recorded attendees (`409 NO_ATTENDEES`). At least one eligible
participant must be recorded as attending; if nobody attended (e.g., the meeting was
cancelled), the moderator must abandon the draft with an `abandonmentNote` instead.

---

### MinutesAttendee

Records who actually attended a specific meeting. Drives the Absent field in the
finalized minutes email and keeps `assignedInAbsentia` synchronized in both
directions while the Minutes is in `draft` status (ADR-010):
- Recording a participant as attending (`POST /minutes/{id}/attendees`) clears
  `assignedInAbsentia = false` on all ActionItems they own in that draft Minutes.
- Removing a participant's attendance (`DELETE /minutes/{id}/attendees/{userId}`,
  e.g., if they left early before tasks were finalized) sets `assignedInAbsentia = true`
  on all ActionItems they own in that draft Minutes.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `minutesId` | UUID | FK → Minutes NOT NULL | |
| `userId` | UUID | FK → User NOT NULL | |

**Unique constraint:** `(minutesId, userId)`

**Derivation:** Absent = SeriesParticipants (moderator + invited) minus MinutesAttendees.
Informed participants are never listed as absent — they are never expected to attend.

---

### Topic

An agenda item within a Minutes instance. Topics are the unit of carry-forward.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `minutesId` | UUID | FK → Minutes NOT NULL | |
| `title` | VARCHAR(255) | NOT NULL | |
| `type` | ENUM | NOT NULL, DEFAULT `adhoc` | `recurring` or `adhoc` |
| `isOpen` | BOOLEAN | NOT NULL, DEFAULT true | false = resolved |
| `isSkipped` | BOOLEAN | NOT NULL, DEFAULT false | true = carried without discussion |
| `sourceTopicId` | UUID | FK → Topic NULLABLE | Carry-forward provenance |
| `sortOrder` | INTEGER | NOT NULL | Display ordering within Minutes |
| `responsibleId` | UUID | FK → User NULLABLE | Topic-level owner (not item-level) |
| `createdAt` | TIMESTAMP | NOT NULL | |
| `updatedAt` | TIMESTAMP | NOT NULL | |

**Recurring vs. adhoc:** An `adhoc` topic is for items discovered and cleared
within the meeting (reaching `done` or `abandoned` before finalization). A
`recurring` topic carries forward automatically to the next Minutes when that
Minutes is created. If an action item on an `adhoc` topic cannot be resolved and
is transitioned to `deferred`, the parent topic is automatically promoted to
`recurring` (`isOpen = true`) so no non-terminal item can ever disappear. See
ADR-006 (amended 2026-12-25).

**Carry-forward mechanism:** When new Minutes are created for a series, all
`recurring` Topics from the most recent finalized Minutes where `isOpen = true` are
referenced (not copied) in the new Minutes. This is implemented as a new Topic record
with a `sourceTopicId` foreign key pointing back to the originating topic — preserving
the chain while allowing the new instance to accumulate its own InfoItems and
ActionItems.

**isOpen / isSkipped:** These are not mutually exclusive states. A topic can be:
- `isOpen: true, isSkipped: false` — open, under active discussion
- `isOpen: true, isSkipped: true` — explicitly skipped this meeting, carries forward
- `isOpen: false, isSkipped: false` — resolved and closed
- `isOpen: false, isSkipped: true` — not a valid state (skipped implies open)

Finalization does not require all topics to be closed. A minutes with open recurring
topics can be finalized — those topics will carry to the next meeting.

---

### InfoItem

A note, status update, or discussion record within a Topic. Informational — not
a commitment.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `topicId` | UUID | FK → Topic NOT NULL | |
| `text` | TEXT | NOT NULL | |
| `pinnedDate` | DATE | NULLABLE | If set, appears as a dated bullet in output |
| `createdBy` | UUID | FK → User NOT NULL | |
| `createdAt` | TIMESTAMP | NOT NULL | |
| `updatedAt` | TIMESTAMP | NOT NULL | |

**Design note:** InfoItems are the "what we discussed" record. They do not carry
forward independently — they belong to the Topic instance they were created on.
When a recurring Topic carries forward, its InfoItems stay with the original Minutes.
New discussion goes into new InfoItems on the new Topic instance.

---

### ActionItem

A commitment: something someone agreed to do, by a specific date. The core unit
of value in Docket.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `topicId` | UUID | FK → Topic NOT NULL | |
| `title` | VARCHAR(500) | NOT NULL | The commitment, stated plainly |
| `responsibleId` | UUID | FK → User NOT NULL | Single owner |
| `dueDate` | DATE | NULLABLE | Target completion date |
| `priority` | INTEGER | NOT NULL, DEFAULT 3 | 1 (highest) to 5 (lowest) |
| `status` | ENUM | NOT NULL, DEFAULT `open` | `open`, `done`, `deferred`, `abandoned` |
| `isRecurring` | BOOLEAN | NOT NULL, DEFAULT false | Carries forward if open at finalization |
| `sourceActionItemId` | UUID | FK → ActionItem NULLABLE | Carry-forward provenance |
| `assignedInAbsentia` | BOOLEAN | NOT NULL, DEFAULT false | Owner was not present |
| `createdBy` | UUID | FK → User NOT NULL | Who created the record |
| `createdAt` | TIMESTAMP | NOT NULL | |
| `updatedAt` | TIMESTAMP | NOT NULL | |

**Status state machine:**

```
open ──► done
open ──► abandoned   (system-set only — never caller-settable)
open ◄──► deferred
deferred ──► abandoned   (system-set only)
```

`done` and `abandoned` are both terminal. A completed item cannot be reopened.
An abandoned item cannot be reopened, updated, or reassigned — it is a permanent
record of a commitment that was never fulfilled.

**Post-finalization completion (ADR-009):** The lifecycle of a task is separate
from the lifecycle of the meeting that recorded it. Once a Minutes record is
`finalized`, an `open` ActionItem's definition is immutable, but an authorized
participant (`moderator` or `invited`) may still transition its status from
`open` → `done` between meetings via a status-only update (`PATCH /action-items/{id}`
with `{ "status": "done" }`). Any other field edit or status transition
(`deferred`, `open`) on a finalized Minutes returns `409 MINUTES_FINALIZED`.
An item that has already been carried forward (`status = deferred`) cannot be
marked `done` on the older finalized record; completion applies to the active
`open` item. Items marked `done` between meetings do not carry forward as open
work when the next Minutes is created.

`abandoned` is set exclusively by the system in two scenarios:
1. The parent Minutes is abandoned — all `open` and `deferred` items beneath it
   are set to `abandoned` atomically with the Minutes transition.
2. The parent MeetingSeries is archived — all `open` and `deferred` items across
   all Minutes in the series are set to `abandoned`.

No caller can set an ActionItem to `abandoned` directly. This preserves the
integrity of the record: abandonment is a fact about what happened to the
containing context, not a decision made about the item itself.

`deferred` means intentionally postponed; it can return to `open` while the
parent Minutes remains draft. A deferred item at Minutes abandonment or series
archival becomes `abandoned` for the same reason as an open item — the context
that would have resolved it no longer exists.

**Priority:** 1-5 integer, displayed as "1 - Critical", "2 - High", "3 - Medium",
"4 - Low", "5 - Minimal". Default is 3 (Medium), matching 4Minitz behavior.

**assignedInAbsentia:** Set to `true` when the `responsibleId` user was not present
(i.e., not in `MinutesAttendee` for the parent Minutes). While the parent Minutes is
in `draft` status, adding or removing a participant's attendance synchronizes
`assignedInAbsentia` in both directions for all items they own in that draft
(see ADR-010). This flag is surfaced in the action items email and in Keeper's
follow-up messaging. It does not change behavior — assignment in absentia is
explicitly permitted — but it provides context for the owner who receives
unexpected notification.

**Carry-forward:** When new Minutes are created and a recurring Topic is carried
forward, any `open` or `deferred` ActionItems on that Topic are also carried forward.
The carried item is a new record with `sourceActionItemId` pointing to the item it
came from. The original item's `status` is set to `deferred`. Deferring an item on
an `adhoc` topic promotes that topic to `recurring` (`isOpen = true`), guaranteeing
that no non-terminal item can ever disappear. This creates an auditable chain:
you can always reconstruct the full history of a commitment across meetings.

**Keeper implication:** The extraction agent must not filter ActionItems based on
attendee presence. "Jeff will handle that" is a valid commitment regardless of
whether Jeff was in the meeting.

---

### ActionItemNote

A timestamped log entry on an ActionItem. Notes accumulate chronologically and
are never deleted or edited — append-only.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `actionItemId` | UUID | FK → ActionItem NOT NULL | |
| `text` | TEXT | NOT NULL | |
| `phase` | ENUM | NOT NULL | `meeting` or `post-meeting` — set by server, never by caller |
| `authorId` | UUID | FK → User NOT NULL | |
| `createdAt` | TIMESTAMP | NOT NULL | Immutable — the timestamp is the record |

**Design note:** No `updatedAt`. Notes are append-only by design. The timestamp
is part of the meaning — "on this date, this was said about this commitment."
Editing a note would corrupt the audit trail.

**Phase:** The server sets `phase` automatically based on the parent Minutes'
status at the moment the note is created:

- `meeting` — created while the parent Minutes is in `draft` status (i.e., before
  or at finalization). This is the closed set. Once the Minutes is finalized, no
  new `meeting`-phase notes can ever be added to any ActionItem beneath it.
- `post-meeting` — created after the parent Minutes is `finalized`. Represents
  additional context that arrived after the meeting record was closed: a discovered
  dependency, a revised requirement, a follow-up from Keeper.

**Finalization snapshot:** At the moment of finalization, the system locks the
`meeting`-phase note set permanently. The finalization email renders only
`meeting`-phase notes — it is a faithful snapshot of what was known at the meeting,
not a living document. Post-meeting notes accumulate in the full item view but are
visually and structurally distinct from the meeting record.

**The boundary this creates:** "What did we know when we made this commitment?" has
a structural answer — all notes where `phase = meeting`. No timestamp arithmetic
required by consumers. Keeper's follow-up notes are always `post-meeting` because
Keeper acts after finalization; this is automatic, not a convention that can drift.

Keeper appends notes automatically (e.g., "Extracted from transcript — Jeff
confirmed he would handle the API migration by end of sprint" — phase: `meeting`)
and during follow-up (e.g., "Follow-up 2026-03-03: Item overdue, reminder sent
to Jeff Griffith" — phase: `post-meeting`).

---

### Label

A tag that can be applied to ActionItems (and potentially Topics). Two categories:
action labels (classify the type of commitment) and status labels (traffic-light
health indicator).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | UUID | PK | |
| `name` | VARCHAR(100) | UNIQUE NOT NULL | e.g. `Decision`, `Status:GREEN` |
| `category` | ENUM | NOT NULL | `action` or `status` |
| `color` | VARCHAR(7) | NULLABLE | Hex color for UI rendering |
| `isSystem` | BOOLEAN | NOT NULL, DEFAULT false | System labels cannot be deleted |
| `createdAt` | TIMESTAMP | NOT NULL | |

**System labels (seeded on install):**

| Name | Category | Notes |
|---|---|---|
| `Decision` | action | A commitment that is also a recorded decision |
| `Proposal` | action | Under consideration, not yet decided |
| `New` | action | First appearance in the record |
| `Status:GREEN` | status | On track |
| `Status:YELLOW` | status | At risk |
| `Status:RED` | status | Blocked or overdue |

Custom labels can be created by moderators. System labels cannot be deleted.

---

### ActionItemLabel

Junction table. Many-to-many between ActionItem and Label.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `actionItemId` | UUID | FK → ActionItem NOT NULL | |
| `labelId` | UUID | FK → Label NOT NULL | |

**Primary key:** `(actionItemId, labelId)`

**Design note:** This is the junction table that replaces the enum column that
4Minitz's behavior implied was insufficient. A single ActionItem can carry
`Decision` + `Proposal` + `New` simultaneously — observed in the archaeology.

---

### TopicLabel

Junction table. Many-to-many between Topic and Label. Topics can carry status
labels independently of their ActionItems.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `topicId` | UUID | FK → Topic NOT NULL | |
| `labelId` | UUID | FK → Label NOT NULL | |

**Primary key:** `(topicId, labelId)`

---

## State Machines Summary

```
MeetingSeries.status:   active ──────────────────────────────────────► archived

Minutes.status:         draft ───────────────────────────────────────► finalized
                        draft ───────────────────────────────────────► abandoned (requires note)

ActionItem.status:      open ────────────────────────────────────────► done
                        open ◄──────────────────────────────────────► deferred
                        open ────────────────────────────────────────► abandoned (system-set)
                        deferred ────────────────────────────────────► abandoned (system-set)
```

No other state transitions exist. Any API operation that would violate these
transitions must be rejected with HTTP 422.

System-set transitions (`abandoned` on ActionItem) are not directly callable
by API clients. They fire atomically as a side effect of Minutes abandonment
or MeetingSeries archival.

---

## Key Constraints Summary

1. A MeetingSeries must have exactly one `moderator` SeriesParticipant at all times.
2. `ActionItem.responsibleId` must be a `moderator` or `invited` participant in the parent series.
3. Finalized Minutes are immutable — no writes to Minutes, Topic, InfoItem, or ActionItem beneath a finalized Minutes. ActionItemNotes may still be appended after finalization, but only as `post-meeting` phase. The `meeting`-phase note set is permanently closed at finalization.
4. Abandoned Minutes are immutable. No writes to any record beneath an abandoned Minutes are permitted after abandonment, except post-meeting ActionItemNote appends.
5. Archived MeetingSeries are read-only — no new Minutes, no edits to any existing record.
6. ActionItemNotes are append-only — no updates or deletes.
7. Labels marked `isSystem = true` cannot be deleted.
8. `Minutes.previousMinutesId` must reference a Minutes in the same MeetingSeries.
9. A User can hold only one role per MeetingSeries (`SeriesParticipant` unique constraint on `(seriesId, userId)`).
10. A new Minutes cannot be created for a series while any draft Minutes exists anywhere in the chain (`UNRESOLVED_DRAFTS_EXIST`).
11. `abandonmentNote` is required when transitioning a Minutes to `abandoned`. An empty or null note is rejected.
12. ActionItem `abandoned` status is system-set only. No caller may set an ActionItem to `abandoned` directly.

---

## First-Class API Operations (Derived from Domain)

These are not obvious CRUD operations — they are behaviors the domain model
specifically exists to support.

| Operation | Method | Path | Notes |
|---|---|---|---|
| Finalize minutes | POST | `/minutes/{id}/finalize` | Body: `{ notifyResponsibles, notifyAll }`. Irreversible. |
| Get full item history | GET | `/action-items/{id}/history` | Traverses `sourceActionItemId` chain |
| Get my open items | GET | `/users/{id}/open-items` | Cross-series, first-class query |
| Get series timeline | GET | `/series/{id}/minutes` | Returns linked-list chain in order |
| Carry forward topics | POST | `/minutes` | Creating new Minutes triggers carry-forward |
| Archive series | POST | `/series/{id}/archive` | One-way. Series becomes read-only. |
| Append note | POST | `/action-items/{id}/notes` | Append-only. No PUT/PATCH on notes. |

---

## What This Model Does Not Include (Yet)

These are deliberate exclusions for v1, not oversights:

**Attachments.** 4Minitz had file attachments on Minutes. Docket v1 does not.
Binary storage introduces operational complexity disproportionate to v1 value.
The schema reserves space by not adding an `attachments` column — a future
`MinutesAttachment` entity can be added without migration pain.

**Recurrence scheduling.** Docket does not auto-create Minutes on a schedule.
The moderator creates Minutes when a meeting occurs. Scheduling belongs in a
calendar system (Outlook, Google Calendar), not in Docket.

**Full-text search.** Not in v1. The data model supports it (all text fields are
plain text, no JSON blobs) — adding search is an indexing concern, not a schema concern.

**Multi-tenancy / Organizations.** All data is currently scoped to a single Docket
installation. An `Organization` entity wrapping MeetingSeries is the obvious
multi-tenancy path but is deferred until the single-tenant model is proven.

**Audit log.** All entities carry `createdAt` / `updatedAt`. A full audit log of
who changed what and when is deferred to v2. The append-only `ActionItemNote`
table partially satisfies audit requirements for the most sensitive data.

---

## Relationship to Keeper

Docket has no knowledge of Keeper. Keeper is a client of the Docket API.

From Docket's perspective, Keeper is an API consumer that:
- Creates ActionItems (via the standard POST endpoint)
- Appends ActionItemNotes with extraction provenance
- Queries `GET /users/{id}/open-items` to build follow-up messages
- Sets `assignedInAbsentia = true` when the extraction agent detects absent assignment

Docket does not know or care that Keeper uses AI. The `assignedInAbsentia` flag and
the `ActionItemNote` provenance string are the only concessions to the AI extraction
use case, and both are useful to human users as well.

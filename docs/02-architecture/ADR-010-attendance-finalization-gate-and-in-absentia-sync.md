# ADR-010: Attendance Finalization Gate and Bidirectional `assignedInAbsentia` Sync

**Status:** Accepted  
**Date:** 2026-12-30  
**Author:** Jeff Griffith  
**Related:** [docket-domain-model.md](../01-spec/docket-domain-model.md) · [docket-openapi.yaml](../01-spec/docket-openapi.yaml) · [ADR-006](ADR-006-open-items-non-recurring-topics-at-finalization.md)

---

## Context

In 4Minitz — and in real meeting workflows — a draft Minutes record is often created **before** the meeting as an agenda and sent to expected participants. Consequently, every expected participant starts **absent** (`0 attending`) when a draft is created, and attendance is recorded at the start of the meeting (and updated for late-comers or people who leave early).

Two gaps surfaced during Appwalk QA testing and review:

1. **No minimum-attendee finalization gate:** Docket allowed finalizing a meeting with `0` recorded attendees. If nobody attended a meeting, it did not happen and should be canceled/abandoned rather than finalized.
2. **Stale `assignedInAbsentia` flags:** `CreateActionItem` computed `assignedInAbsentia` only at item creation time. If items were added to the agenda before attendance was marked (or carried forward before attendees joined), owners were falsely flagged `assignedInAbsentia = true` even after being marked present. Conversely, if a participant left early and was removed from attendance, commitments that might still change before finalization remained marked `assignedInAbsentia = false`.

---

## Decision

1. **Drafts continue to start with `0 attending`** (no auto-attendance on `POST /minutes`), preserving the pre-meeting agenda workflow.
2. **Require at least one attendee to finalize (`409 NO_ATTENDEES`):**
   - `POST /minutes/{minutesId}/finalize` checks that at least one `MinutesAttendee` exists for that `Minutes`.
   - If none exist, Docket rejects finalization with `409 Conflict` (`title: NO_ATTENDEES`).
   - If a meeting did not occur (e.g., cancelled), the moderator uses `POST /minutes/{minutesId}/abandon` with a required note.
3. **Bidirectional `assignedInAbsentia` synchronization during `Draft`:**
   - `POST /minutes/{minutesId}/attendees` sets `assignedInAbsentia = false` on every `ActionItem` in that draft `Minutes` where `responsibleId == userId`.
   - `DELETE /minutes/{minutesId}/attendees/{userId}` sets `assignedInAbsentia = true` on every `ActionItem` in that draft `Minutes` where `responsibleId == userId`.
   - Once `Minutes` is finalized, attendance and `assignedInAbsentia` are frozen with the meeting record.
4. **`keeper-web` controls for Draft Minutes:**
   - Make attendee/absent pills clickable toggles on Draft minutes (`POST` / `DELETE` `/api/minutes/{id}/attendees`).
   - Expose a Draft-only **Change date** action backed by existing `PATCH /api/minutes/{id}` (`scheduledFor`).
   - Clarify `Abandon` as **Cancel / Abandon** and display `abandonmentNote` in the read-only banner on abandoned meetings.

---

## Consequences

- Both `docket-azure` and `docket-portable` enforce `409 NO_ATTENDEES` and bidirectional `assignedInAbsentia` synchronization identically (ADR-001).
- The `in absentia` signal in What's New and notifications accurately reflects final meeting attendance regardless of whether items were added before or after attendance was checked.
- Automated tests that finalize a draft Minutes must record at least one attendee first, mirroring real meeting usage.

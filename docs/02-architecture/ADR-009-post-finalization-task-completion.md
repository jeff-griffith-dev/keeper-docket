# ADR-009: Post-Finalization Task Completion (`Open → Done` Between Meetings)

**Status:** Accepted  
**Date:** 2026-12-30  
**Author:** Jeff Griffith  
**Related:** [docket-domain-model.md](../01-spec/docket-domain-model.md) · [docket-openapi.yaml](../01-spec/docket-openapi.yaml) · [ADR-006](ADR-006-open-items-non-recurring-topics-at-finalization.md)

---

## Context

In the original v0.1.0 domain model, `Minutes` finalization enforced blanket immutability on `PATCH /action-items/{id}` via `EnsureEditable()`. That prevented **any** change to an `ActionItem` once its parent `Minutes` was finalized — including marking an open task `Done`.

In real-world use (and surfaced directly during Appwalk persona testing), this created a broken workflow:
- Finalizing minutes is supposed to freeze **what was agreed at the meeting** (the task's definition: title, due date, priority, owner, scope).
- The **lifecycle of the task** is separate from the lifecycle of the meeting: work is normally completed *between* meetings, not only during a draft meeting.
- Blocking `Open → Done` on finalized minutes forced users to create a new draft meeting just to mark completed work done — and caused *My Commitments* (`keeper-web`) to fail with `409 MINUTES_FINALIZED` on open items from finalized meetings.

Docket already separated meeting-record immutability from post-meeting progress in two places:
1. `ActionItemNote` distinguishes `Meeting`-phase notes (frozen at finalization) from `PostMeeting`-phase notes (appendable after finalization).
2. `CreateMinutes` carry-forward already transitions `ActionItem.Status` (`Open → Deferred`) on finalized minutes when the next meeting is created.

---

## Decision

Separate **commitment definition immutability** from **task completion** on finalized `Minutes`:

1. On a **`Finalized`** `Minutes`, `PATCH /action-items/{actionItemId}` permits **only** a status-only completion request:
   - `status` is `"done"` (case-insensitive), **and**
   - all definition fields (`title`, `dueDate`, `priority`, `isRecurring`, `sourceActionItemId`) are omitted (`null`).
2. Every other mutation on a finalized `Minutes` — editing any definition field, combining a definition edit with `status: "done"`, or requesting `status: "deferred"` / `"open"` — continues to fail with `409 MINUTES_FINALIZED`.
3. `ActionItem.MarkDone()` still enforces `Status == Open`, so:
   - Historical items already carried forward to a newer meeting (`Status == Deferred`) cannot be marked `Done` out of order (`409 INVALID_STATUS_TRANSITION`).
   - Already-terminal items (`Done` / `Abandoned`) cannot be modified (`409`).
4. `Abandoned` `Minutes` remain completely read-only (`422 MINUTES_ABANDONED`).
5. When the next `Minutes` is created in the series, `CreateMinutes` carries forward only `Open` and `Deferred` items as before, so items completed between meetings do not carry forward as open work.

---

## Consequences

- Users can mark open commitments **Done** between meetings from *My Commitments*, the Item view, or a Finalized Meeting view without creating a dummy draft meeting.
- Commitment definitions recorded in finalized minutes remain strictly immutable.
- Both Docket implementations (`src/docket-azure` and `src/docket-portable`) enforce the exact same rule, preserving two-stack parity (ADR-001).
- `keeper-web` hides `Defer` on finalized items (since deferring/re-scoping belongs in a meeting) while allowing `✓ done` and post-meeting notes.

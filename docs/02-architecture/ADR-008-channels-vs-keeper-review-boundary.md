# ADR-008: Channels vs. Keeper Review Boundary (No Write Before Confirmation)

**Status:** Accepted  
**Date:** 2026-12-25  
**Author:** Jeff Griffith  
**Related:** [ADR-002](ADR-002-keeper-docket-split.md) · [INT-001](../04-intents/INT-001-keeper-capture.md)

---

## Context

In the first Slack prototype (Feb 2026), Keeper tried to do everything inside the Slack thread: auto-creating meeting series when none existed, writing extracted commitments directly to Docket before human review, parking multi-series state in an in-memory `_pending` dict, and asking users to `"React ✅ to confirm"` with no reaction handler.

This conflated two very different responsibilities:
- **Where discussions happen** (Slack, Teams, Outlook)
- **Where commitments are reviewed and confirmed** (Keeper)

---

## Decision

Establish a strict three-layer boundary:

1. **Channels (Slack, Teams, Outlook)** are **intake and status surfaces only**:
   - Accept transcripts (mentions, file uploads, or future feeds).
   - Post lightweight status messages and links back to Keeper.
   - Never serve as the authoritative review/confirmation UI, and never auto-create a `MeetingSeries` during transcript ingestion.

2. **Keeper (`keeper-web` + agent backend)** is the **staging, review, and confirmation console**:
   - Persists extracted proposals (surviving restarts).
   - Presents each proposed commitment with its verbatim transcript evidence quote, resolved/unresolved owner status, meeting-date-anchored due date, `Adhoc`/`Recurring` topic type, and reconciliation matches against Draft carried-forward items.
   - Writes to Docket **only after explicit human confirmation in Keeper**.

3. **Docket** remains the **system of record** (ADR-002, ADR-003):
   - Exposes a stack-neutral REST API.
   - Has no knowledge of channels, staging proposals, or Keeper internals.

Series creation belongs in scheduling/management (`keeper-web`), not in the Slack transcript ingestion flow.

---

## Consequences

- `keeper-portable` stops writing directly to Docket on Slack mention/file share and removes Slack auto-series creation.
- `keeper-web` gains a Submit Transcript / Review Proposals console backed by Keeper's persistent staging store.
- The review workflow is identical regardless of intake channel (Slack today; Teams/Outlook/email later), keeping Goal Line 2 clean.

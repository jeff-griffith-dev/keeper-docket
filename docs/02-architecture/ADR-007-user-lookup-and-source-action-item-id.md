# ADR-007: User Lookup (`GET /users`) and `sourceActionItemId` on ActionItem Write Endpoints

**Status:** Accepted  
**Date:** 2026-12-25  
**Author:** Jeff Griffith  
**Related:** [INT-001](../04-intents/INT-001-keeper-capture.md) · [docket-openapi.yaml](../01-spec/docket-openapi.yaml)

---

## Context

Two API surface gaps blocked Keeper and `keeper-web` from complying with Docket's own domain model:

1. **No user lookup endpoint:** `POST /users`, `GET /users/{id}`, and `PATCH /users/{id}` exist, but there is no way to list users or look up a user by email/name. As a result, Keeper assigned every extracted commitment to `DOCKET_STUB_USER_ID`, and `keeper-web` hardcoded `resolveResponsible()` to `"Dev User (Stub)"`.
2. **Spec drift on `sourceActionItemId`:** During Session 3 (2026-02-27), `sourceActionItemId` was added to `CreateActionItemRequest` and `UpdateActionItemRequest` in code, but neither `docket-openapi.yaml` nor an ADR recorded it, and the endpoint did not validate that the referenced item exists in the same series or avoid cycles.

---

## Decision

1. **Add `GET /users`** with optional query parameters:
   - `?email=<addr>` — case-insensitive normalized match (returns 0 or 1 user in an array, keeping a single response shape).
   - `?q=<text>` — case-insensitive substring match against `displayName` or `email`.
   - With no filter, returns all users ordered by `displayName`.
   - This is a standard core resource endpoint (not Keeper-specific), preserving ADR-002.

2. **Formally accept `sourceActionItemId` on `ActionItemCreate` and `ActionItemUpdate`** in the OpenAPI spec and domain model, with server-side validation:
   - Referenced `ActionItem` must exist (`404` otherwise).
   - Referenced `ActionItem` must belong to the same `MeetingSeries` (`422` otherwise).
   - Self-reference or cycle in the `sourceActionItemId` chain is rejected (`422`).
   - Primary carry-forward continues to happen server-side in `CreateMinutes` (per ADR-006); caller-supplied `sourceActionItemId` exists for legitimate lineage links (such as reconciliation/migration or linking an item to an earlier commitment in the same series).

---

## Consequences

- Both Keeper and `keeper-web` can resolve real users instead of stub IDs.
- `docket-openapi.yaml` and `docket-feature-spec.md` are aligned with the implementation.
- `GetActionItemHistory` is scoped to the item's `SeriesId` and guards against cycles.
- Any Goal Line 2 implementation of Docket must expose `GET /users` and the same `sourceActionItemId` validation rules.

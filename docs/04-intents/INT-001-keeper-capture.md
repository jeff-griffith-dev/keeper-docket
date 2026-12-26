# INT-001: Keeper capture. A transcript becomes confirmed commitments in Docket

**Status:** Done (2026-12-26 — live evals & full-stack E2E passed)
**Originator:** Jeff Griffith
**Drafted:** 2026-09-21; **Decisions locked:** 2026-12-25
**Goal Line:** Goal Line 1 — single working, tested stack (`docket-azure` + `keeper-portable` + `keeper-web`), with stack-neutral specs and evals so Goal Line 2 can prove stack independence.

> **Related docs:** [INT-001-plan.md](INT-001-plan.md) · [ADR-006](../02-architecture/ADR-006-open-items-non-recurring-topics-at-finalization.md) · [ADR-007](../02-architecture/ADR-007-user-lookup-and-source-action-item-id.md) · [ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md)

---

## 1. Problem
In Professional Services and project delivery, meetings produce verbal commitments that are poorly captured, inconsistently followed up, and hard to audit after the fact. Teams need a reliable path from a meeting transcript to a structured, auditable commitment record in Docket — **without** losing items, misattributing owners, or silently writing unreviewed AI output into the permanent record.

This project also has two goal lines:
- **Goal Line 1:** Ship a working, tested product on **one stack** first (`docket-azure` + `keeper-portable` + `keeper-web`).
- **Goal Line 2:** Build a second implementation from the same stack-neutral specs, prompts, and evals to demonstrate that the problem and spec come first, and the tools are chosen to fit.

## 2. Why the first attempt stalled
The Slack Keeper prototype (Feb 26–27, 2026) ran end to end quickly, then bogged down in hand-testing and rework. Auditing the code against Docket's specs showed why:

| Area | Docket's spec says | First attempt did |
|---|---|---|
| Owner | `responsibleId` is a real user | Every item went to `DOCKET_STUB_USER_ID`; `responsible_name` was dropped |
| Meeting date | `scheduledFor` is when the meeting happened | Used `now()`. Prompt had no meeting date, so *"next week"*, *"Friday"*, *"end of month"* had no anchor |
| Confirmation | Review & confirm before committing to Docket | Wrote to Docket first, then posted `"React ✅ to confirm"` with no reaction handler |
| Review surface | Channels are intake/status only; review happens in Keeper | Tried to drive confirmation in Slack |
| Topic types | `Adhoc` / `Recurring` only (`TopicType.cs`) | Prompt and code defaulted to `Discussion`, silently coerced to `Adhoc` |
| Priority scale | `1` (Critical) to `5` (Minimal), default `3` | Prompt used inverted `1` (Low) to `4` (Critical), default `2` |
| Carry-forward | `Adhoc` items resolve in-meeting; unresolved items become `Recurring` so no item ever disappears | `FinalizeMinutes` blocked `Open` only, letting `Deferred` on `Adhoc` disappear; Keeper patched the gap with a fuzzy `_match_deferred_item()` word-overlap matcher |
| API spec drift | OpenAPI had no `sourceActionItemId` on create/update, no `409` on finalize, no `GET /users` | Code added `sourceActionItemId` without updating OpenAPI or writing an ADR |
| Docket bugs | Real participants can be marked as attendees; notes include author; consistent JSON errors | `AddAttendee` had an inverted `participant != null` check; missing auth checks; missing `.ThenInclude(n => n.Author)`; `UnresolvedDraftsException` used PascalCase |
| Provenance / Absentia | `meeting`-phase provenance note and `assignedInAbsentia` | Not written / not set |
| Pending state | Survives process restart | Stored in an in-memory `_pending` dict |
| Packaging & tests | Docket: 167 green tests | Keeper: `flask` missing from `requirements.txt`, hardcoded `verify=False`, zero tests/evals |

## 3. Desired outcome
1. A transcript arrives via a channel (Slack `.txt`/`.md`/mention) or directly in `keeper-web`.
2. Keeper extracts proposed commitments using versioned prompts anchored to the **meeting date**, including a **verbatim evidence quote**, valid `TopicType` (`Adhoc`/`Recurring`), and Docket's priority scale (`1–5`, default `3`).
3. Proposals are persisted (surviving restarts) and **nothing is written to Docket** until reviewed and confirmed in **Keeper (`keeper-web`)**.
4. During review in `keeper-web`, the reviewer selects/verifies the series and meeting date, resolves unknown or role-only owners (e.g. `"Project Manager"`) via `GET /users`, reconciles mentions against already-carried-forward Draft items (avoiding duplicates), and edits/rejects/confirms each item.
5. On confirmation, Keeper writes only through Docket's public API with real `responsibleId`s, `assignedInAbsentia`, and `meeting`-phase provenance notes.
6. **No item ever disappears:** deferring an item on an `Adhoc` topic promotes that topic to `Recurring` (and keeps it `isOpen = true`), and `FinalizeMinutes` blocks both `Open` and `Deferred` items on non-`Recurring` topics.
7. A **human** finalizes Minutes in `keeper-web`, which surfaces ADR-006 blockers inline.

## 4. Acceptance criteria
- [x] All Docket bugs, auth gaps, spec drift, and the `Adhoc → Recurring` carry-forward invariant are fixed with regression tests; `dotnet test` green (**176/176**).
- [x] Given the eval fixtures (live run with `claude-sonnet-4-6`), Keeper extracts commitments with verbatim evidence quotes, resolves relative dates against the meeting date (`bridge_meeting_1`: recall `1.0`, precision `1.0`, `4/4` dates/owners/quotes; `date_and_role_edge_cases`: recall `1.0`, precision `1.0`; `bridge_meeting_2`: recall `1.0`, `2/2` dates/owners, `4/4` grounded quotes, precision `0.5` — also captured the 2 carried-forward status updates), uses only `Adhoc`/`Recurring`, uses priority `1–5`, and flags `Project Manager` as `role_or_unknown`.
- [x] Nothing is written to Docket before confirmation in `keeper-web` (verified live: `0` Draft Minutes created prior to commit; `422` when owner unresolved).
- [x] Every written item has a real `responsibleId` (never silently `DOCKET_STUB_USER_ID`), `assignedInAbsentia` properly set/derived (`Priya` → `true` verified live), and a `meeting`-phase provenance note containing the source quote and hydrated `author`.
- [x] Restarting Keeper mid-proposal does not lose staged proposals (SQLite `StagingStore`, covered by restart persistence unit test).
- [x] Clean Meeting 2 end-to-end run: Meeting 1 finalized (`409 UNRESOLVED_ITEMS` gate → `Done` + `Defer` auto-promotes `Adhoc → Recurring`) → Meeting 2 Draft created with Docket-owned carry-forward → Meeting 2 transcript reconciled in `keeper-web` → no duplicates, 2-node lineage chain verified via `GET /action-items/{id}/history` with zero manual Scalar patching.
- [x] `keeper-web` has zero `alert()` stubs for core workflows (`openSeries`, *New series*, *New meeting*, *Add topic*, inline `+ add`, *Add note*, `resolveResponsible`).

## 5. Affected systems
- `docs/` — Intent, plan, ADRs (006 amendment, 007, 008), OpenAPI, domain model, feature spec, README.
- `src/docket-azure/` — Bug fixes, `Adhoc → Recurring` promotion, `FinalizeMinutes` guard, `GET /users`, auth checks, cycle guard, error casing, regression tests.
- `src/keeper-portable/` — Versioned prompt/schema, persistent staging store, confirmation-triggered writer, eval suite & unit tests, packaging & SSL config fixes.
- `src/keeper-web/` — Submit Transcript / Review Proposals console, real `GET /users` resolution, remaining CRUD dialogs.

## 6. Constraints
- Keeper uses Docket's public API only — no Keeper-specific endpoints in v1 (ADR-002).
- Prompts, schemas, and evals must remain **stack-neutral** to preserve Goal Line 2.
- Paper trail maintained: intent → plan → CHANGELOG → ADRs.

## 7. Out of scope (for INT-001)
- Proactive follow-up and `"Keeper, what's up today?"` briefings (that is `INT-002`).
- Second-stack implementation / Azure Keeper (`Goal Line 2`, after Goal Line 1 is complete).
- Calendar/email ingestion and cross-series `Engagement` grouping (ADR-005 v2).
- `CapturedTranscript` as a Docket entity (v2 candidate).

## 8. Resolved decisions (2026-12-25)
1. **Two goal lines:** Goal Line 1 finishes one working, tested stack first; Goal Line 2 builds the second stack from the same specs/evals to demonstrate stack independence.
2. **Channel vs. Keeper boundary (ADR-008):** Slack/Teams/Outlook are intake & status channels only. All review, editing, and confirmation happen **in Keeper (`keeper-web`)** before writing to Docket.
3. **Carry-forward invariant (ADR-006 amendment):** Per `docket-feature-spec.md` §7, `Adhoc` topics are for requirements discovered and cleared before the next meeting. When an item cannot be resolved in-meeting, the topic becomes `Recurring` so no non-terminal item can ever disappear. Docket owns carry-forward mechanically; Keeper reconciles transcript mentions against Draft carried-forward items during review.
4. **User resolution (ADR-007):** Add `GET /users` (list / optional email filter) to Docket. Keeper matches names and channel hints; reviewer resolves unknowns before write.
5. **Finalization:** Human finalizes in `keeper-web`. Keeper writes confirmed items to Draft Minutes; UI surfaces ADR-006 blockers inline.
6. **Series creation:** Belongs to the scheduling/management flow (`keeper-web`), not the Slack transcript flow.
7. **Eval set:** Seed with the recovered *Bridge Project Kickoff* Meeting 1 transcript (`2026-02-26`) plus a synthetic Meeting 2 follow-up transcript (since Meeting 2 wasn't saved in `Chat_003.txt`).
8. **Single-item abandon:** Deferred for UI decision in Phase 3 (current domain model keeps `Abandoned` system-set only).

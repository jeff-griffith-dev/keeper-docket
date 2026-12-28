# INT-004 Plan: Docket — Portable Stack (Python / FastAPI / SQLAlchemy 2.0)

**Intent:** [INT-004-docket-portable.md](INT-004-docket-portable.md)  
**Status:** Complete (2026-12-28) — Phases 1–5 verified (`docket-portable` 12/12 pytest, live PostgreSQL 16 smoke test passed, live 2×2 stack interop E2E 11/11 passed across both Pure Portable and Cross-Stack `.NET 10 + Python`)  
**Date:** 2026-12-28  
**Related ADRs:** [ADR-001](../02-architecture/ADR-001-two-stack.md) · [ADR-002](../02-architecture/ADR-002-keeper-docket-split.md) · [ADR-003](../02-architecture/ADR-003-docket-as-api.md) · [ADR-006](../02-architecture/ADR-006-open-items-non-recurring-topics-at-finalization.md) · [ADR-007](../02-architecture/ADR-007-user-lookup-and-source-action-item-id.md)

---

## Summary of Phases

| Phase | Target | Gate to exit |
|---|---|---|
| **1** | `src/docket-portable/` — Project scaffold, SQLAlchemy 2.0 ORM models, DB session/seeding, RFC 7807 error middleware, dev identity dependency | App boots cleanly (`/health` 200), seeds dev user & system labels, SQLite + PostgreSQL URL config verified |
| **2** | Users, Labels, MeetingSeries & Participants endpoints + domain services | `pytest` green for Users (`?email=`, `?q=`, `/open-items`), Labels (system label `403`), Series archive, Participants RBAC & last-moderator guard |
| **3** | Minutes, Attendees, Carry-Forward, Finalize & Abandon endpoints + domain services | `pytest` green for pre-creation gate (`409 UNRESOLVED_DRAFTS_EXIST`), mechanical carry-forward, `AddAttendee` (`404`/`422`/`409`), `FinalizeMinutes` ADR-006 gate (`409 UNRESOLVED_ITEMS`), and `Abandon` |
| **4** | Topics, InfoItems, ActionItems, `Adhoc → Recurring` Defer Promotion, Lineage History, Notes & Label Assignment | `pytest` green for `Adhoc → Recurring` promotion, `sourceActionItemId` validation & cycle guard, `GET /action-items/{id}/history`, `meeting`/`post-meeting` notes with hydrated `author`, and full Meeting 1 → Meeting 2 workflow |
| **5** | Full 2×2 Stack Interop E2E (`keeper-portable` + `docket-portable` AND `stack-azure` + `docket-portable`), Postgres `docker-compose.yml` check, `start-dev.ps1` & Docs | All E2E matrices green with zero UI/Keeper edits; existing suites (`180` + `26` + `18`) still 100% green; `CHANGELOG.md` & `README.md` updated |

---

## Phase 1 — Scaffold, ORM Schema, Seeding & Error Plumbing (`src/docket-portable/`)

### 1.1 Layout
```
src/docket-portable/
├── README.md
├── requirements.txt             ← fastapi, uvicorn, sqlalchemy, psycopg[binary], pydantic, httpx, pytest
├── env.template                 ← DATABASE_URL (sqlite default / postgresql+psycopg://), PORT=57528, DOCKET_ENV=Development
├── docker-compose.yml           ← Optional PostgreSQL 16 service for local Postgres testing (ADR-001)
├── run.py                       ← Uvicorn entry point (default http://localhost:57528)
├── src/docket/
│   ├── __init__.py
│   ├── config.py                ← Settings (DATABASE_URL, DOCKET_ENV, PORT, STUB_USER_ID)
│   ├── db.py                    ← SQLAlchemy 2.0 engine (SQLite WAL/FK pragma + Postgres), session factory, init & seed
│   ├── models.py                ← ORM entities matching docket-domain-model.md exactly
│   ├── exceptions.py            ← Domain exception hierarchy + RFC 7807 FastAPI exception handler
│   ├── schemas.py               ← Pydantic v2 request/response DTOs (strict camelCase serialization)
│   ├── auth.py                  ← Current-user dependency (honors X-Dev-User-Id in Development/Testing only)
│   ├── services/
│   │   ├── user_service.py
│   │   ├── series_service.py
│   │   ├── minutes_service.py
│   │   ├── topic_service.py
│   │   ├── action_item_service.py
│   │   └── label_service.py
│   └── api/
│       ├── app.py               ← create_app() factory (testable with TestClient + isolated DB)
│       ├── users.py
│       ├── series.py
│       ├── minutes.py
│       └── resources.py         ← topics, info-items, action-items, notes, labels
└── tests/
    ├── conftest.py              ← Isolated temp SQLite DB & FastAPI TestClient fixtures
    ├── test_users_and_labels.py
    ├── test_series_and_participants.py
    ├── test_minutes_and_carry_forward.py
    ├── test_topics_and_action_items.py
    └── test_workflows_and_dev_identity.py
```

### 1.2 Exact Parity Checklist (verified against `src/docket-azure/` before coding)
- Inspect `src/docket-azure/src/Docket.Domain/` and `Docket.Api/Endpoints/` during Phase 1 so every response DTO field name, status code, enum casing (`Active`, `Draft`, `Adhoc`, `Open`, `Moderator`, `meeting`, `post-meeting`), and seeded system label matches `docket-azure` 100%.
- SQLite foreign-key enforcement (`PRAGMA foreign_keys=ON`) enabled via SQLAlchemy connect event so referential integrity matches PostgreSQL.
- **Gate:** `create_app()` boots cleanly, `GET /health` returns `200`, dev stub user & system labels seeded idempotently.

---

## Phase 2 — Users, Labels, Series & Participants

### 2.1 Users (`/users`, `/users/{userId}`, `/users/{userId}/open-items`)
- `GET /users?email=&q=` — case-insensitive exact email filter and substring displayName/email search (ADR-007).
- `POST /users` — unique email (`409 EMAIL_EXISTS`), returns `201`.
- `GET /users/{userId}`, `PATCH /users/{userId}` — `404` when missing, `409` on duplicate email.
- `GET /users/{userId}/open-items?seriesId=&project=` — caller must match `userId` (`403 FORBIDDEN` otherwise); returns open/deferred items assigned to the user across non-archived/active contexts with `seriesId`, `seriesName`, `minutesId`, `topicTitle`, `assignedInAbsentia`, `dueDate`, `priority`, `status`, `createdAt`.

### 2.2 Labels (`/labels`, `/labels/{labelId}`)
- Seeded system labels (`isSystem = true`) protected against update/delete (`403 SYSTEM_LABEL`).
- Duplicate label names rejected (`409 DUPLICATE_LABEL`).

### 2.3 MeetingSeries & Participants (`/series*`)
- `POST /series` creates `Active` series and auto-adds caller as `Moderator`.
- `GET /series?status=&project=` returns series visible to the caller (participant in series).
- `GET /series/{id}`, `PATCH /series/{id}` (Moderator only; `409 SERIES_ARCHIVED` if archived).
- `POST /series/{id}/archive` (Moderator only; one-way `Active → Archived`; abandons any open Draft Minutes & open items).
- `GET/POST /series/{id}/participants`, `PATCH/DELETE /series/{id}/participants/{userId}` (Moderator-only mutations, `409 DUPLICATE_PARTICIPANT`, last-moderator guard `422`).
- **Gate:** `pytest tests/test_users_and_labels.py tests/test_series_and_participants.py` 100% green.

---

## Phase 3 — Minutes, Attendees, Carry-Forward, Finalize & Abandon

- `GET /series/{seriesId}/minutes?status=` — participant read access; ordered chronologically.
- `POST /minutes` — Moderator only; rejects archived series (`409`), enforces **pre-creation gate** (`409 UNRESOLVED_DRAFTS_EXIST` with `unresolvedMinutes: [{ id, scheduledFor }]`); links `previousMinutesId` to latest `Finalized` minutes; mechanically carries forward open `Recurring` topics (including `Skipped` topics) and their `Open`/`Deferred` items with `sourceActionItemId` lineage!
- `GET /minutes/{id}`, `PATCH /minutes/{id}` (globalNote / scheduledFor; Draft + Moderator only).
- `POST /minutes/{id}/attendees` & `DELETE /minutes/{id}/attendees/{userId}` — Moderator/Invited participants only (`404` non-participant, `422` `Informed`, `409` duplicate).
- `POST /minutes/{id}/finalize` — Moderator only; enforces **ADR-006 (amended)**: collects all `Open` and `Deferred` items on non-`Recurring` (`Adhoc`) topics and throws `409 UNRESOLVED_ITEMS` with `blockingItemIds`; otherwise marks `Finalized` + `finalizedAt`.
- `POST /minutes/{id}/abandon` — Moderator only; marks Draft `Abandoned` and sets open items on that Draft to `Abandoned`.
- **Gate:** `pytest tests/test_minutes_and_carry_forward.py` 100% green.

---

## Phase 4 — Topics, InfoItems, ActionItems, Notes, Lineage & Label Assignments

- `GET/POST /minutes/{id}/topics`, `GET/PATCH/DELETE /topics/{id}` — `Adhoc`/`Recurring` only, `isOpen`, `isSkipped`, `sortOrder`, Draft-only edits.
- `POST /topics/{id}/info-items`, `PATCH/DELETE /info-items/{id}` — Draft-only edits.
- `POST /topics/{id}/action-items`, `GET/PATCH /action-items/{id}`:
  - Priority `1..5` (default `3`), `assignedInAbsentia` derived from attendees when omitted (or explicit override).
  - **ADR-007 `sourceActionItemId` validation:** target must exist in the same `MeetingSeries`, no self-reference or cycle (`422`).
  - **ADR-006 (amended) `Adhoc → Recurring` defer promotion:** updating an item to `Deferred` on an `Adhoc` topic promotes that topic to `Recurring` and ensures `isOpen = true`.
  - `Abandoned` status cannot be set directly via `PATCH` (system-set only via Abandon Minutes / Archive Series).
- `GET /action-items/{id}/history` — walks `sourceActionItemId` chain oldest → newest with cycle guard and series scoping.
- `POST /action-items/{id}/notes` — participant auth check; stamps `phase = "meeting"` while Minutes are `Draft` and `"post-meeting"` once `Finalized`; returns hydrated `author` object.
- `POST /action-items/{id}/labels`, `DELETE /action-items/{id}/labels/{labelId}` — participant auth check, `409 LABEL_ALREADY_APPLIED`.
- **Gate:** Full `pytest` suite 100% green across all unit, contract, and multi-meeting workflow tests.

---

## Phase 5 — 2×2 Stack Interop E2E, PostgreSQL Check & Wrap-Up

1. **Pure Portable Stack E2E (`keeper-web` → `keeper-portable` → `docket-portable`):**
   - Full `INT-001` (Meeting 1 stage → review → unresolved owner `422` → commit → finalize `409 UNRESOLVED_ITEMS` → `Done` + `Defer` `Adhoc → Recurring` promotion → Meeting 2 mechanical carry-forward → lineage history) + `INT-002` (What's New, Mark caught up, Watch, Personal Reminder, real user switching) — zero changes to `keeper-web` or `keeper-portable`.
2. **Cross-Stack E2E (`keeper-web` → `stack-azure` .NET 10 → `docket-portable` Python):**
   - Live swap checks proving .NET 10 Keeper talks seamlessly to Python Docket.
3. **PostgreSQL verification:** Run `pytest` or smoke check against `docker-compose.yml` Postgres 16 if Docker Desktop is running (or validate DDL/dialect cleanly).
4. **Tooling & paper trail:**
   - Update `start-dev.ps1` with `-DocketStack azure|portable` alongside `-KeeperStack portable|azure`.
   - Re-verify existing untouched suites (`docket-azure` **180/180**, `stack-azure` **26/26**, `keeper-portable` **18/18**).
   - Update `src/docket-portable/README.md`, `README.md`, `RUNNING.md`, `CHANGELOG.md`, `INT-004-docket-portable.md` (`Done`), and `INT-004-plan.md` (`Complete`).

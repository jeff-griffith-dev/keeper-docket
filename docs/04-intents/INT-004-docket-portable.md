# INT-004: Docket — Portable Stack in Python (Goal Line 2, Part 2)

**Status:** Done (2026-12-28 — 12/12 `docket-portable` pytest, live PostgreSQL 16 smoke test, and 11/11 live 2×2 stack interop E2E checks passing with zero changes to `keeper-web`, `keeper-portable`, `stack-azure`, or `docket-azure`)  
**Originator:** Jeff Griffith  
**Drafted:** 2026-12-28  
**Goal Line:** Goal Line 2 (Part 2 of 2) — build the platform-agnostic **Docket** REST API (`src/docket-portable/`, Python / FastAPI / SQLAlchemy) from the exact same domain model, OpenAPI contract, and ADRs as `src/docket-azure` (.NET 9), completing the full two-stack matrix promised in ADR-001.

> **Related docs:** [INT-004-plan.md](INT-004-plan.md) · [docket-domain-model.md](../01-spec/docket-domain-model.md) · [docket-feature-spec.md](../01-spec/docket-feature-spec.md) · [docket-openapi.yaml](../01-spec/docket-openapi.yaml) · [ADR-001](../02-architecture/ADR-001-two-stack.md) · [ADR-002](../02-architecture/ADR-002-keeper-docket-split.md) · [ADR-006](../02-architecture/ADR-006-open-items-non-recurring-topics-at-finalization.md) · [ADR-007](../02-architecture/ADR-007-user-lookup-and-source-action-item-id.md)

---

## 1. Problem

With `INT-003` complete, **Keeper** now has two independent implementations (`keeper-portable` in Python and `stack-azure` in .NET 10) sharing `src/core/` and dropping cleanly behind `keeper-web`.

**Docket**, however, still exists only as `src/docket-azure` (.NET 9 + EF Core). To finish Goal Line 2 and prove ADR-001's full two-stack claim — that *both* Keeper and Docket are genuinely stack-independent — we need **Docket — Portable Stack (`src/docket-portable/`)** implemented in Python against `docs/01-spec/docket-openapi.yaml` and `docs/01-spec/docket-domain-model.md`, capable of replacing `docket-azure` behind `keeper-web`, `keeper-portable`, and `stack-azure` by changing `DOCKET_BASE_URL` alone.

## 2. Desired outcome

1. **Full OpenAPI & Domain Model Parity (`src/docket-portable/`)**
   - Python 3.12+ **FastAPI** + **SQLAlchemy 2.0** + **Pydantic v2** + **uvicorn** service implementing all **26 paths** in `docket-openapi.yaml` plus `/health`, OpenAPI docs (`/docs`), and dev-only `X-Dev-User-Id` acting-user support.
   - Enforces every domain rule from `docket-domain-model.md`, `docket-feature-spec.md`, ADR-006 (amended), and ADR-007:
     - Contextual participant authorization (`Moderator`, `Invited`, `Informed`), last-moderator guard, and read-only archived series.
     - Pre-creation gate (`409 UNRESOLVED_DRAFTS_EXIST` with `unresolvedMinutes`), mechanical carry-forward of open `Recurring` topics (preserving `Skipped` topics) and non-terminal items with `sourceActionItemId` lineage.
     - *No Item May Disappear* invariant: deferring an item on an `Adhoc` topic auto-promotes that topic to `Recurring` (`isOpen = true`), and `FinalizeMinutes` blocks both `Open` and `Deferred` items on non-`Recurring` topics with `409 UNRESOLVED_ITEMS` + `blockingItemIds`.
     - `AddAttendee` validation (`404` non-participant, `422` `Informed`, `409` duplicate), `assignedInAbsentia` derivation/override, `sourceActionItemId` same-series & cycle validation, series-scoped cycle-guarded `GET /action-items/{id}/history`.
     - Phase-aware append-only `ActionItemNote` (`meeting` while Draft, `post-meeting` once Finalized) with hydrated `author`.
     - Seeded dev stub user (`00000000-0000-0000-0000-000000000001`) and protected system labels (`403 SYSTEM_LABEL`).
     - RFC 7807 `application/problem+json` error payloads matching `docket-azure` error codes and camelCase JSON shapes.
2. **PostgreSQL-Ready, Zero-Friction Local Dev (ADR-001)**
   - Configurable `DATABASE_URL` via SQLAlchemy 2.0:
     - Defaults to local SQLite (`docket-portable-dev.db`) so developers and `pytest` run immediately with zero external dependencies (mirroring `docket-azure`'s SQLite-in-dev / Azure-SQL-in-prod pattern).
     - Includes `psycopg` driver support and a `docker-compose.yml` for PostgreSQL so production/containerized Postgres runs out of the box.
3. **Complete 2×2 Stack Interoperability Matrix**
   - Changing `DOCKET_BASE_URL` lets **any** Keeper (`keeper-portable` or `stack-azure`) and **`keeper-web`** talk to **either** Docket (`docket-azure` or `docket-portable`) with **zero code changes** to `keeper-web`, `keeper-portable`, or `stack-azure`.
   - `start-dev.ps1` supports both `-DocketStack azure|portable` and `-KeeperStack portable|azure`.

## 3. Acceptance criteria

- [x] `src/docket-portable/` implements all 26 `docket-openapi.yaml` endpoints + `/health` + dev-only `X-Dev-User-Id` header support, with clean ORM/mapper/router layering.
- [x] Comprehensive `pytest` suite (**12/12 passed**) covers domain invariants, auth/RBAC, pre-creation gate, mechanical carry-forward, `Adhoc → Recurring` defer promotion, `409 UNRESOLVED_ITEMS` finalization blocker, `AddAttendee`, `sourceActionItemId` cycle guard, lineage history, notes phase/author hydration, system label protection, dev identity header (and Production ignore), OpenAPI path completeness, and full multi-meeting workflows.
- [x] Pure-Python Portable Stack E2E (`keeper-web` → `keeper-portable` → `docket-portable`) passed **6/6** live checks (`INT-001` carry-forward + ADR-006 promotion + `INT-002` What's New, Watch, Personal Reminder, user switching) with **zero changes to `keeper-web` or `keeper-portable`**.
- [x] Cross-stack E2E (`keeper-web` → `stack-azure` .NET 10 [live Azure AI Foundry `gpt-4o`] → `docket-portable` Python) passed **5/5** live checks (Teams `/api/messages` staging → user reconciliation → commit + provenance notes into Python Docket → What's New aggregation) with **zero changes to `stack-azure`**.
- [x] Live **PostgreSQL 16** smoke test passed via `docker compose up -d` (`postgresql+psycopg://docket:docket@127.0.0.1:5433/docket`): all 12 tables created, 6 system labels & dev user seeded, ADR-006 defer promotion, carry-forward, and 2-node lineage history verified.
- [x] Existing suites remain completely untouched: `docket-azure` **180/180**, `stack-azure` **26/26**, `keeper-portable` **18/18**.
- [x] `start-dev.ps1` (`-DocketStack azure|portable -KeeperStack portable|azure`), `src/docket-portable/README.md`, `README.md`, `RUNNING.md`, and `CHANGELOG.md` updated.

## 4. Affected systems

- `src/docket-portable/` — New Python FastAPI + SQLAlchemy 2.0 Docket implementation, `pytest` suite, `docker-compose.yml` (PostgreSQL), `env.template`, and `README.md`.
- `start-dev.ps1`, `README.md`, `RUNNING.md`, `CHANGELOG.md`, `docs/04-intents/INT-004-*`.
- `src/docket-azure/`, `src/keeper-portable/`, `src/stack-azure/`, `src/keeper-web/` — **Zero product changes** (proving the OpenAPI contract boundary across all 4 combinations).

## 5. Constraints

- **Spec authority:** `docs/01-spec/docket-domain-model.md` and `docs/01-spec/docket-openapi.yaml` win. Do not add Keeper-specific endpoints (ADR-002).
- **Exact JSON & error parity:** All response JSON keys are `camelCase`, enums match `docket-azure` (`Active`/`Archived`, `Draft`/`Finalized`/`Abandoned`, `Adhoc`/`Recurring`, `Open`/`Done`/`Deferred`/`Abandoned`, `Moderator`/`Invited`/`Informed`, `meeting`/`post-meeting`), and RFC 7807 error payloads match `ExceptionHandlingMiddleware.cs`.
- **Clean Python packaging:** Self-contained `.venv` + `requirements.txt` inside `src/docket-portable/`; no `.env` or `*.db` files committed.

## 6. Out of scope (for INT-004)

- Production JWT/OAuth2 authentication middleware (stays cleanly swappable behind the current-user dependency, matching `docket-azure`'s `StubCurrentUserService`).
- Alembic production migration scripts beyond schema creation / PostgreSQL DDL compatibility (can be layered on later).
- ADR-005 v2 cross-series `Engagement` schema.

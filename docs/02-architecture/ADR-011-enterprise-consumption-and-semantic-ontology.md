# ADR-011: Enterprise Consumption Plane, Semantic Ontology Layer, and External References

**Status:** Proposed (Draft — Open for Experimentation & Review)  
**Date:** 2026-12-30  
**Author:** Jeff Griffith  
**Related:** [ADR-002](ADR-002-keeper-docket-split.md) · [ADR-003](ADR-003-docket-as-api.md) · [ADR-005](ADR-005-meetingseries-scope.md) · [ADR-008](ADR-008-channels-vs-keeper-review-boundary.md) · [docket-domain-model.md](../01-spec/docket-domain-model.md) · [docket-openapi.yaml](../01-spec/docket-openapi.yaml)

---

## Context

ADRs 002, 003, and 008 established Docket as a standalone, stack-neutral transactional REST API — the system of record for meeting commitments. That architecture solves operational capture and personal daily follow-up (Keeper + `keeper-web`).

What has not yet been designed is the broader enterprise question: **how does Docket serve the rest of the enterprise?**

Once Docket holds a structured, auditable history of commitments across meetings and engagements, downstream consumers immediately emerge:

1. **In-meeting AI assistants (e.g., Copilot):** *"In a meeting, a participant asks Copilot what was previously decided on topic X, who owns the open commitments, or what slipped since last month."*
2. **Change management & commercial justification:** *"A project manager needs to justify a change order and asks an agent to work with Docket to prepare an activity, scope-addition, and decision summary across meetings."*
3. **Project health & completion assessment:** *"A project manager asks an agent to determine current project completion status based on agenda action item status, carry-forward churn, and overdue trends."*
4. **QA process validation & cross-system governance:** *"How many times has a specific JIRA item (e.g., `PROJ-1234`) appeared in an agenda — and how many times was it actively discussed vs. skipped?"*

### The Three-Silo Integration Problem

This is the classic enterprise data-consumption problem well known in document generation and reporting systems (for example, finding the rated premium for a specific coverage on a coverable for an insurance declarations page):

- The **business analyst** knows how the concept appears in the UI.
- The **DBA** knows which physical tables store the rows.
- The **domain / process owner** knows how workflow transitions mutate rows over time.
- Yet **no downstream consumer can reliably write the query** without waiting for UAT sample data, manually "lining things up," and writing brittle multi-table joins in downstream code.

Even with Docket's clean 11-table relational model, a downstream reporting analyst or AI agent writing raw queries against Docket's database will quietly produce **confident wrong answers** unless Docket's workflow semantics are explicitly encoded.

---

## Why Not Pre-Built SQL Views or Custom Reporting Endpoints?

Two traditional approaches were considered and rejected as the primary enterprise integration mechanism:

1. **Pre-built SQL views (`v_jira_agenda_counts`, `v_change_order_summary`, etc.):**  
   Views are brittle. Each view encodes an answer to one narrow, anticipated question and rarely generalizes to the next question a PM, auditor, or QA engineer asks. Maintaining a sprawling library of one-off views creates schema coupling and conflicting metric definitions.
2. **Widening Docket's transactional REST API for ad-hoc analytics:**  
   Adding reporting/aggregation endpoints to Docket's operational API bloats the contract (contradicting [ADR-003](ADR-003-docket-as-api.md)) and still forces Docket to anticipate every consumer's query shape in advance.

**What we want instead:** Define a **certified semantic ontology** over Docket's base tables so that any "smart service" (Copilot, a PM change-order agent, a QA validator, or a BI platform) has the verified domain vocabulary, join paths, and state-machine rules required to **compose its own queries dynamically** to feed its own view of Docket.

---

## Proposed Decision Direction

### 1. Two Complementary Contracts for Docket

Keep Docket's operational and analytical planes cleanly separated:

| Plane | Contract / Artifact | Purpose | Primary Consumers |
|---|---|---|---|
| **Transactional Plane** (existing, v1) | [docket-openapi.yaml](../../docs/01-spec/docket-openapi.yaml) | Authoritative writes, state-machine enforcement, immutability, live user workflows | Keeper, `keeper-web`, Copilot/Power Automate write connectors |
| **Enterprise Analytical / Integration Plane** (proposed, v2) | **Certified Semantic Ontology** (candidate: NVIDIA Auto-Ontology / Apache OSI YAML + MCP) over a **read-only** database interface | Ad-hoc reporting, change management, QA validation, cross-system enterprise joins | Copilot read tools, PM/QA agents, BI tools, enterprise data platforms |

**Guardrails preserved from existing ADRs:**
- Keeper continues to write to and read from Docket **only through Docket's public REST API** ([ADR-002](ADR-002-keeper-docket-split.md)).
- Deterministic operational endpoints such as Keeper's `/whats-new` remain deterministic API workflows — never replaced by LLM-generated SQL.
- The semantic ontology layer is **strictly read-only** and sits against Docket's base tables (or a read replica), never bypassing Docket's write invariants.

### 2. Ship a Pre-Certified Base Ontology Alongside `docket-openapi.yaml`

Because Docket is distributed as a standalone product ([ADR-003](ADR-003-docket-as-api.md)), Docket can ship a **versioned, pre-certified semantic ontology artifact** (e.g., portable Apache OSI YAML compatible with NVIDIA Auto-Ontology) right alongside `docket-openapi.yaml`.

Adopting organizations no longer have to wait for UAT data to reverse-engineer Docket's schema: they start with Docket's certified concepts out of the box and extend the ontology to connect Docket to their own Jira, Azure DevOps, ServiceNow, CRM, or PSA tables.

### 3. Core Docket Domain Semantics the Ontology Must Certify

Rather than relying on SQL views, the ontology must formally define Docket's non-obvious workflow rules directly over the base tables (`meeting_series`, `series_participants`, `minutes`, `minutes_attendees`, `topics`, `info_items`, `action_items`, `action_item_notes`, `labels`, `topic_labels`, `action_item_labels`):

- **Authoritative meeting record:** `minutes.status = 'Finalized'` represents the official record; `Draft` is work-in-progress; `Abandoned` records a cancelled/uncompleted meeting (with required `abandonment_note`).
- **Agenda appearance vs. active discussion:** `topics.is_skipped = true` means a recurring topic appeared on the agenda without discussion; `is_skipped = false` means it was actively covered.
- **Carry-forward lineage (anti-double-counting):** `topics.source_topic_id` and `action_items.source_action_item_id` form provenance chains across meetings. When an item carries forward, the prior row transitions to `status = 'Deferred'` and a new `Open` row is created. Counting distinct commitments requires identifying chain roots/leaves rather than summing every row; counting **carry-forward churn** means measuring chain length.
- **Derived absence:** There is no `absentees` column. Absent expected participants are `series_participants` (`role IN ('Moderator', 'Invited')`) who have no matching row in `minutes_attendees` (`Informed` participants are never absent). `action_items.assigned_in_absentia` captures whether the owner was absent when finalized.
- **Note phases:** `action_item_notes.phase = 'Meeting'` is the frozen snapshot of what was known at finalization; `'PostMeeting'` is subsequent execution or follow-up context.
- **Priority polarity:** `action_items.priority` runs `1` (Critical / highest) to `5` (Minimal / lowest).
- **Terminal abandonment:** `action_items.status = 'Abandoned'` is system-set only (parent Minutes abandoned or Series archived), distinct from `Done` and `Deferred`.

### 4. Vendor-Agnostic External References (Proposed v2 Schema Extension)

Cross-system queries such as *"how many times has `PROJ-1234` appeared in an agenda?"* or *"summarize all meeting activity tied to Change Order `CHG-0412`"* reveal a gap in v1: Docket currently stores `external_calendar_id` on `MeetingSeries` and `external_id` on `User`, but has **no structured external reference link** on `Topic` or `ActionItem`. Relying on free-text `LIKE` matching over titles and notes is fragile (typos, shorthand, or renamed carried-forward topics).

**Design principle:** Docket must **never** add vendor-specific columns or separate reference types per external service (no `jira_key`, `servicenow_id`, `ado_work_item_id` schema proliferation). External system identity is **data, not schema**.

**Recommended shape (mirroring Docket's existing `Label` + junction-table idiom):**

- **`ExternalReference`** (shared registry of external artifacts):
  - `id` (UUID, PK)
  - `system` (VARCHAR, NOT NULL — canonical provider/namespace, e.g. `jira`, `ado`, `servicenow`, `github`, `sow`, `change_order`)
  - `externalKey` (VARCHAR, NOT NULL — e.g. `PROJ-1234`, `CHG0041290`)
  - `url` (VARCHAR, NULLABLE — optional deep link)
  - `displayLabel` (VARCHAR, NULLABLE — optional human title hint)
  - `createdAt` (TIMESTAMP, NOT NULL)
  - **Unique constraint:** `(system, externalKey)`
- **Typed junction tables** (matching `TopicLabel` / `ActionItemLabel`):
  - **`TopicExternalReference`** (`topicId` FK → `Topic`, `externalReferenceId` FK → `ExternalReference`, optional `relationship` tag such as `references` | `tracks` | `deliverable_for`)
  - **`ActionItemExternalReference`** (`actionItemId` FK → `ActionItem`, `externalReferenceId` FK → `ExternalReference`, optional `relationship` tag)
  - *(Extensible later to `SeriesExternalReference` if needed for engagement/SOW/CRM links — directly informing [ADR-005](ADR-005-meetingseries-scope.md).)*

**Why typed junctions over a single polymorphic `(entity_type, entity_id)` table:**
1. **Zero per-vendor types:** Every external service (Jira, ServiceNow, ADO, CRM, SOW) uses the exact same `ExternalReference` table — adding a new external tool requires zero migrations.
2. **True M:N across meetings:** One external item (`PROJ-1234`) exists once and links cleanly across multiple Topics, ActionItems, Minutes, and MeetingSeries; conversely, one Topic can reference both a Jira Epic and a Change Order.
3. **Native database foreign keys:** PostgreSQL and Azure SQL enforce referential integrity directly, and automated ontology builders (like NVIDIA Auto-Ontology) can discover the exact relational join graph (`external_references ← topic_external_references → topics → minutes → meeting_series`) automatically without polymorphic guesswork.

*(Status note: No v1 schema changes are made by this proposal. External references remain a v2 candidate pending experimentation below and alignment with [ADR-005](ADR-005-meetingseries-scope.md).)*

### 5. Security & Confidentiality Boundary (Mandatory Prerequisite for Production)

Docket enforces `SeriesParticipant` authorization and multi-party confidentiality (e.g., customer-facing weekly meetings vs. internal vendor PM loading meetings in [ADR-005](ADR-005-meetingseries-scope.md)) in the application layer, not at the database layer.

Giving an external smart service or in-meeting Copilot agent direct SQL access to Docket's database **without scoping** would risk leaking confidential internal series to unauthorized participants. Any production deployment of the enterprise analytical layer must enforce **caller-scoped visibility** via one of:
- Database Row-Level Security (PostgreSQL RLS / Azure SQL RLS) keyed to the caller's `SeriesParticipant` membership (and future confidentiality tier), **or**
- A read-only analytical execution gateway that injects mandatory `series_id` / audience filters before executing ontology-generated queries.

---

## Exploration Plan Against the Current Database (No Schema Changes Yet)

Before committing to any v2 schema changes or formalizing a semantic ontology artifact, we will run a structured evaluation of **NVIDIA Auto-Ontology** against the existing `docket-portable` PostgreSQL 16 schema:

1. **Seed a realistic evaluation database** in `docket-portable` (PostgreSQL 16):
   - Multiple `MeetingSeries` (including customer-facing and internal PM series).
   - Multi-meeting `Minutes` chains with `Finalized`, `Draft`, and `Abandoned` records.
   - Recurring `Topics` with `source_topic_id` lineage, including skipped meetings (`is_skipped = true`) and topic renames across meetings.
   - `ActionItems` with `source_action_item_id` carry-forward chains, `assigned_in_absentia = true`, post-finalization `Done` completions, `Meeting` vs. `PostMeeting` notes, and priority 1–5 spread.
   - Realistic external identifiers (e.g., `PROJ-1234`, `CHG-0412`) embedded in current v1 fields (`title`, `info_items.text`, `labels`) to establish a baseline before adding `ExternalReference`.
2. **Run Auto-Ontology `Build` on the raw current schema** (zero SQL views):
   - Document what Auto-Ontology infers accurately out of the box vs. where it misinterprets Docket's rules (lineage chains, derived absence, skipped topics, priority polarity, abandoned vs. deferred).
3. **Certify Docket's domain ontology** inside Auto-Ontology (human-in-the-loop review) and export the portable ontology spec.
4. **Test the four enterprise consumption scenarios** via Auto-Ontology's Answer / MCP interface:
   - In-meeting Copilot lookup (*"What was previously decided and what is still open on X?"*)
   - Change-order activity justification summary
   - Project completion status from agenda action items
   - QA validation (*"How many times has `PROJ-1234` appeared on a finalized agenda, and how many times was it actively discussed vs. skipped?"*)
5. **Evaluate findings:**
   - Verify whether certified ontology definitions over base tables cleanly eliminate the need for custom SQL views.
   - Measure specifically where missing `ExternalReference` tables cause query ambiguity or false counts (providing hard evidence for the v2 `ExternalReference` design).
   - Record concrete results in an amendment to this ADR before opening a v2 Intent (`INT-005`).

---

## Open Questions (To Resolve Through Experimentation)

1. **Recursive lineage in Text-to-SQL:** How reliably do Auto-Ontology + target LLMs generate recursive CTEs over `topics.source_topic_id` and `action_items.source_action_item_id` (and `minutes.previous_minutes_id`) when given certified ontology instructions vs. needing any structural assist (such as a `root_topic_id` / `root_action_item_id` column on the base table)?
2. **External reference population:** If `ExternalReference` is added in v2, should Keeper auto-extract patterns like `PROJ-1234` / `CHG-0412` during transcript review (`INT-001` staging flow) for human confirmation, or should references also be attachable via API/UI?
3. **Authorization model for enterprise agents:** Should read-only enterprise agents authenticate as a specific human caller (inheriting that user's `SeriesParticipant` visibility) or as a scoped service principal bound to specific engagements/series?
4. **Two-stack parity ([ADR-001](ADR-001-two-stack.md)):** Should the shipped ontology spec stay SQL-dialect-neutral (Apache OSI) so the same certified semantic definitions apply to both `docket-portable` (PostgreSQL) and `docket-azure` (Azure SQL)?

---

## Spike Results — 2026-12-30 (NVIDIA Auto-Ontology Against Unmodified `docket-portable` Schema)

Executed a live spike outside the main repo (`c:\Projects\4Minitiz\auto-ontology-spike`) against a seeded PostgreSQL database using `docket-portable`'s exact unmodified 12-table schema (`docket_eval`), powered by **Anthropic `claude-sonnet-4-6`** (via a lightweight OpenAI-compatible proxy) and **local CPU ONNX embeddings (`BAAI/bge-small-en-v1.5`, 384-dim)**.

### 1. Automated `Build` Findings (Zero Human Input)
- **Catalog ingest + local CPU embeddings:** 12 tables, 83 columns, 95 embedding rows completed in **18.4s** on a 4-core i7-7700HQ CPU (1–2s per 32-row batch after warmup, \$0 embedding cost).
- **Semantic compilation:** Completed cleanly (~2 minutes, zero errors). Automatically identified all **9 core business Terms** and correctly classified all **3 junction tables** (`minutes_attendees`, `action_item_labels`, `topic_labels`) as bridge-table SQL attributes rather than noisy standalone terms.
- **What `Build` missed (requiring human certification):**
  - `ActionItem.priority` had no polarity (`1, 2, 3` observed, unknown which is highest).
  - `ActionItem.status` did not capture that `Deferred` marks a superseded predecessor row in a `source_action_item_id` carry-forward chain.
  - `ActionItem.is_recurring` was misdescribed as a recurring calendar schedule rather than carry-forward behavior.
  - `Minutes.version` was misdescribed as incrementing rework revisions rather than `0 = Draft / 1 = Finalized`.

### 2. Before vs. After Certification Scoreboard (Zero DB Views, Zero Schema Changes)

All four enterprise questions were run **before** certification (raw `Build` draft) and **after** certifying general Docket rules (Term/Column descriptions + one reusable semantic SQL attribute, `Authoritative Current Commitments`, capturing latest finalized rows in carry-forward chains):

| Test Scenario | Ground Truth | Uncertified Draft (`Build` Only) | Certified Ontology (Zero DB Views) | Key Lesson |
|---|---|---|---|---|
| **Q1 — QA JIRA Agenda Count (`PROJ-1234`)** | **4** finalized appearances (**3** discussed, **1** skipped — includes M3 where recurring topic was renamed) | ❌ **3** (2 discussed, 1 skipped) — `t.title ILIKE '%PROJ-1234%'` missed renamed topic M3 | ❌ **Still 3** (2 discussed, 1 skipped) — agent ignored prose warning and still used `t.title ILIKE '%PROJ-1234%'` | **Proves relational `ExternalReference` is required.** Advisory ontology text cannot reliably overcome missing relational join keys when topics are renamed across meetings. |
| **Q2 — PM Change Order (`CHG-0412` Summary)** | 4 finalized meetings across 2 series, Elena requested, 48 hrs estimate + 14 unbilled discovery hrs, 2 open follow-ups | ✅ Complete & accurate across both series | ✅ Complete & richer (joined `minutes_attendees` bridge + labels into 4-section report) | **Validates ontology over brittle views** — and **proves confidentiality risk**: internal vendor margin notes (*"14 unbilled discovery hours"*) were blended with customer-facing meetings. |
| **Q3 — PM Project Completion (`Acme Portal` vs `Contoso Billing`)** | Acme: **55.6%** (5 Done, 4 Open / 9 distinct); Contoso: **100%** (2/2) | ❌ **33.3%** (3 Done, 3 Open, 3 Deferred) — filtered `source_action_item_id IS NULL` (obsolete root rows!) | ✅ **55.6%** (5 Done, 4 Open / 9); Contoso: **100%** (2/2) | **Major validation of certified semantic building blocks:** eliminated a 22-point "confident wrong answer" by encoding the carry-forward leaf rule once inside the ontology. |
| **Q4 — In-Meeting Copilot (Critical Open + Absent-Assigned)** | **1** Critical Open (Priya, Nov 3, present); **2** Open In Absentia (Marcus, Priya) | ❌ Double-counted unfinalized `Draft` Nov 10 item and falsely flagged Priya as absent | ✅ **Exact match:** 1 Critical Open + 2 Open In Absentia — dynamically reused `Authoritative Current Commitments` | **Validates dynamic composition:** one certified semantic definition fixed *both* Q3 and Q4 across completely different query shapes without any SQL views. |

### 3. Requirements Surfaced for Any Enterprise Solution (Tool-Agnostic)

1. **Certified semantic building blocks generalize where SQL views do not:** Defining `Authoritative Current Commitments` once inside the semantic layer fixed multiple distinct enterprise queries (`Q3`, `Q4`) with zero database views.
2. **External artifact tracking needs a real relational anchor (`ExternalReference`), not text search:** Even with certified prose instructions, the agent fell back to `t.title ILIKE '%PROJ-1234%'` and silently undercounted whenever a carried-forward topic was renamed (`Q1`). Structured `ExternalReference` + typed junctions (`TopicExternalReference`, `ActionItemExternalReference`) — carried forward automatically with recurring topics/items — is validated as a real v2 schema requirement.
3. **Caller-scoped visibility (RLS or scoped query gateway) is mandatory before external/in-meeting use:** `Q2` proved how seamlessly an unrestricted analytical agent crosses from customer-facing series into internal PM margin discussions.
4. **Local CPU embeddings are sufficient for Docket-sized schemas:** `BAAI/bge-small-en-v1.5` (384-dim ONNX) ran smoothly on laptop CPU with \$0 inference cost and solid retrieval.
5. **Tooling portability observations on NVIDIA Auto-Ontology:**
   - **Strengths:** Clean automatic term + bridge-table discovery, strong human certification workflow, built-in MCP server, and portable **Apache Ossie YAML** export (`146 KB` exported cleanly).
   - **Friction to note:** Heavy deployment footprint (5 containers including Postgres 17 + `pgvector` + Next.js + Prisma + 2 FastAPI services), hard-coded chat model-prefix routing (`openai/`/`azure/`/`aws/`), NVIDIA-specific `extra_body` fields on `/embeddings` (required a small proxy shim to use Anthropic + local CPU embeddings), and Windows CRLF checkout sensitivity on container shell scripts.

### 4. Follow-Up A/B Experiment — Adding Vendor-Agnostic `ExternalReference` Tables (`docket_eval` Only)

Added `external_references(id, system, external_key, url, display_label, created_at)` + `topic_external_references(topic_id, external_reference_id, relationship)` + `action_item_external_references(action_item_id, external_reference_id, relationship)` to the spike database `docket_eval` (preserving the renamed topic M3 and both `Abandoned`/`Draft` traps), restarted ingestion for incremental compilation (`35s`), and re-tested `Q1` plus two cross-reference queries:

| Stage | Result on `Q1` (`PROJ-1234` Finalized Agenda Count) | What Happened |
|---|---|---|
| **1. Unmodified schema (uncertified)** | ❌ `3` (`2` discussed, `1` skipped) | `t.title ILIKE '%PROJ-1234%'` missed renamed topic M3 |
| **2. Unmodified schema (certified prose only)** | ❌ `3` (`2` discussed, `1` skipped) | Advisory prose warning on `Topic.Title` did not override `ILIKE` |
| **3a. `ExternalReference` tables added (before updating stale `Topic` prose)** | `Q1B` (meeting list) ✅ **4**; `Q1C` (all external systems + authoritative commitments) ✅ **exact match**; `Q1` verbatim ❌ still `3` | Auto-Ontology immediately discovered the new relational join path for `Q1B`/`Q1C`, **but stale pre-`ExternalReference` prose on `Topic` still pulled `Q1` back to `ILIKE`!** |
| **3b. `ExternalReference` tables + updated `Topic` & certified `External Reference`** | ✅ **4** (`3` actively discussed, `1` skipped) in `17.6s` | Joined `external_references → topic_external_references → topics → minutes` cleanly with `er.system = 'jira' AND er.external_key = 'PROJ-1234' AND m.status = 'Finalized'` — **4 / 4 enterprise questions now exact!** |

**Two concrete engineering takeaways from the A/B test:**
- **Vendor-agnostic `ExternalReference` works as designed:** One shared registry (`system` as data: `'jira'`, `'change_order'`, etc.) + typed junction tables gave Auto-Ontology native FKs to join across both topics and authoritative commitments (`Q1C` answered across *all* systems in one dynamically composed query, zero SQL views).
- **Schema and ontology must evolve together:** Stage 3a proved that stale ontology prose actively degrades retrieval even after the right relational tables exist. Treating a versioned semantic ontology artifact as a co-maintained contract alongside `docket-openapi.yaml` and DB migrations is a real requirement.



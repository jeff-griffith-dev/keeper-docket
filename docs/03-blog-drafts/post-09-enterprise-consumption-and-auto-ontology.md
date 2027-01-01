# Beyond the REST API: How Does Docket Serve the Enterprise? (An NVIDIA Auto-Ontology Spike)

*Post 9 of the Keeper/Docket series — reviving dead open source with modern AI tools*  
*(Covering [ADR-011](../02-architecture/ADR-011-enterprise-consumption-and-semantic-ontology.md) at commit `dc9dc46` and the v1 portable ontology deliverable [docket-ontology.v1.ossie.yaml](../01-spec/docket-ontology.v1.ossie.yaml) at commit `0ac6bca`)*

---

Through [Post 8](./post-08-persona-qa-with-appwalk.md), Keeper/Docket was focused on getting commitments *into* Docket cleanly and helping an individual user act on them every morning. That solves capture and personal follow-up.

It leaves a much bigger question unanswered: **once Docket holds an auditable history of commitments across meetings and projects, how does it serve the rest of the enterprise?**

Not through `keeper-web` — through every other system and role in the building:

- **In a meeting:** someone asks Copilot what was previously decided on a topic, which critical items are still open, or what was assigned in absentia.
- **Change management:** a project manager needs to justify a change order and asks an agent to pull an activity, scope-addition, and effort summary across every finalized meeting.
- **Portfolio health:** a PM wants current project completion status based on agenda action items — without double-counting carried-forward commitments.
- **QA & process validation:** a QA lead asks *"how many times has JIRA item `PROJ-1234` appeared on a finalized agenda — and how many of those times was it actually discussed versus skipped?"*
- **Weekly reporting:** a document analyst or delivery lead asks *"what query do I need to pull weekly JIRA defect closures?"* — without queuing another ticket for a harried offshore DBA.

---

## The Three-Silo Problem (Borrowed From Document Generation)

My background is in enterprise document generation systems and insurance policy administration stacks. The single hardest problem in that world is deceptively simple:

> *"When a document analyst needs to display the rated premium for a coverage on a coverable on the declarations page, how do they find it?"*

- The **BA** can tell you where the coverable and coverage appear in the UI.
- The **DBA** can tell you which physical tables hold the rows.
- **Underwriting** can tell you what the rating engine mutates in the database.
- **Nobody can write the query that pulls the price.**

Every time I've had to solve that problem, I had to wait until the line-of-business system reached UAT, pull sample data, "line things up" by hand, and write multi-table joins in downstream ECMAScript 3. Not one document generation customer I have worked with has an up-to-date data glossary — if they have one at all.

The traditional enterprise workaround is pre-built SQL views (`v_jira_agenda_counts`, `v_change_order_summary`, `v_weekly_defects`). In practice, **views are brittle**: each view hard-codes yesterday's question, rarely generalizes to the next one, and quietly drifts out of sync. Widening Docket's transactional REST API ([ADR-003](../02-architecture/ADR-003-docket-as-api.md)) for ad-hoc reporting has the exact same problem.

What we actually want is a **certified semantic ontology** sitting over Docket's read-only base tables — exposed over **MCP** — so any "smart service" has the verified domain vocabulary, join paths, and workflow rules to compose its own queries dynamically.

That led me to spike **[NVIDIA Auto-Ontology](https://github.com/NVIDIA/auto-ontology)** (Apache 2.0, part of NVIDIA's Agent Knowledge Foundation) against Docket's actual database. My rule going in: **don't shape the problem to the tool** — use the tool to surface the real requirements for an enterprise consumption layer.

---

## Running the Spike: Anthropic + Local CPU Embeddings Against Unmodified Docket

Rather than modifying Docket first, we spun up Auto-Ontology in a separate local sandbox against a seeded PostgreSQL database built from `docket-portable`'s **exact unmodified 12-table v1 schema** (`meeting_series`, `series_participants`, `minutes`, `minutes_attendees`, `topics`, `info_items`, `action_items`, `action_item_notes`, `labels`, `topic_labels`, `action_item_labels`, `users`).

We deliberately seeded real-world Docket traps:
- Two series on the same project (`Acme Portal Redesign — Weekly Status` and `Internal DesignCo PM & QA Sync`) plus a completed second project (`Contoso Billing`).
- Multi-meeting carry-forward chains (`source_topic_id`, `source_action_item_id`) where superseded predecessors transition to `Deferred` and the latest finalized row holds `Open` or `Done`.
- A **skipped** recurring topic (`is_skipped = true`, appeared on the agenda without discussion).
- A **renamed** recurring topic (Meeting 3 dropped `PROJ-1234` from `topics.title` even though `source_topic_id` and its child action items still tracked it).
- Two non-finalized traps: an **`Abandoned`** meeting (Oct 27) and an unfinalized **`Draft`** agenda (Nov 3, starting with `0` attendees per [ADR-010](../02-architecture/ADR-010-attendance-finalization-gate-and-in-absentia-sync.md)).

### Two Practical Integration Quirks (and a \$0 Local Embedding Surprise)
Reading Auto-Ontology's actual model-client code before running it surfaced two NVIDIA-specific quirks:
1. Chat routing (`llm_invoke.py`) only selects `ChatOpenAI` (and activates built-in Claude tool-calling support) when the model name starts with `openai/`, `azure/`, or `aws/`.
2. Embeddings (`embedding.py`) inject three NVIDIA-only `extra_body` fields (`input_type`, `truncate`, `modality`) that standard OpenAI/Azure endpoints reject.

A ~130-line local FastAPI proxy bridged both without forking a single line of NVIDIA's code — routing chat to **Anthropic `claude-sonnet-4-6`** and serving embeddings locally on CPU via `fastembed` (**`BAAI/bge-small-en-v1.5`**, 384-dim ONNX).

Two surprises right away:
- **Local CPU embeddings worked smoothly on an Intel i7-7700HQ laptop:** 95 catalog rows embedded in **15.9 seconds** (`1–2s` per 32-row batch after warmup, **\$0.00** cost). You don't need a GPU or cloud embedding bill for Docket-sized schemas.
- **Total Anthropic spend for the entire day's spike** (full 12-table semantic compilation, 3-table incremental compilation, 12+ automated queries across three A/B stages, plus interactive Chat testing): **\$2.52** (~700K input tokens, ~8K output tokens).

---

## Act 1: Automated `Build` Works — and Still Produces "Confident Wrong Answers"

Auto-Ontology's automated `Build` pass finished in ~2 minutes with zero errors. It accurately discovered all **9 business Terms** and recognized all **3 junction tables** (`minutes_attendees`, `action_item_labels`, `topic_labels`) as bridge-table join attributes rather than noisy standalone entities.

Then we asked the four enterprise questions **before** any human certification. **Three of the four came back confidently wrong:**

| Question | Ground Truth | Uncertified (`Build` Only) | Why It Failed |
|---|---|---|---|
| **Q1 — QA JIRA Agenda Count (`PROJ-1234`)** | **4** finalized (`3` discussed, `1` skipped) | ❌ **3** (`2` discussed, `1` skipped) | `t.title ILIKE '%PROJ-1234%'` silently missed Meeting 3 where the recurring topic was renamed |
| **Q2 — PM Change Order (`CHG-0412` Summary)** | 4 finalized meetings across 2 series, 48 hr estimate + 14 unbilled discovery hrs, 2 open follow-ups | ✅ Complete & accurate | Crossed effortlessly from customer meetings into the **internal PM sync** (exposing an enterprise confidentiality requirement!) |
| **Q3 — PM Project Completion (`Acme` vs `Contoso`)** | Acme **55.6%** (`5` Done, `4` Open / 9); Contoso **100%** | ❌ **33.3%** (`3` Done, `3` Open, `3` Deferred) | Tried to avoid double-counting with `source_action_item_id IS NULL` — which selected **obsolete `Deferred` root rows** instead of latest finalized leaves! |
| **Q4 — In-Meeting Copilot (Critical + Absent)** | **1** Critical Open (Priya, Nov 3, present); **2** Open In Absentia | ❌ Listed Priya's critical item **twice** and falsely flagged her as absent | Omitted `m.status = 'Finalized'`, pulling in the unfinalized Nov 3 `Draft` agenda (which starts with `0` attendees!) |

`Q3` is the insurance declarations-page bug in miniature. Nothing in the physical DDL tells an LLM that in Docket's carry-forward workflow, the *root* row freezes at `Deferred` while the *latest finalized leaf* holds the current truth. It produced a crisp Markdown table off by **22 percentage points**.

---

## Act 2: Certifying Domain Rules Fixes `Q3` and `Q4` — With Zero SQL Views

Next, we certified **only general Docket domain rules** inside Auto-Ontology's Glossary (still zero database views, zero schema changes, zero question-specific hardcoding):
- Certified `ActionItem.priority` (`1 = Critical` → `5 = Minimal`), `Minutes.status` (`Finalized` as authoritative default vs. `Draft` / `Abandoned`), and `ActionItem.assigned_in_absentia` (drafts start with 0 attendees).
- Added **one** reusable semantic SQL attribute on `Action Item`: **`Authoritative Current Commitments`** (selecting the latest finalized `Open`/`Done` row per `source_action_item_id` chain).
- Added prose guidance on `Topic` and `Topic.Title` warning that recurring topics can be renamed across meetings.

Re-running the exact same four questions produced an immediate split:

- **Q3 flipped from `33.3%` → exact `55.6%`** (`5` Done, `4` Open / `9`; Contoso `100%`).
- **Q4 flipped to exact match** (`1` Critical Open for Priya on Nov 3, present; `2` Open In Absentia for Marcus and Priya). Crucially, the agent dynamically reused the **same** `Authoritative Current Commitments` semantic definition across both `Q3` and `Q4` with completely different groupings, joins, and filters — proving that certified semantic building blocks generalize where SQL views do not.
- **Q1 STILL failed (`3` instead of `4`)!** Even with explicit certified prose warning about renamed recurring topics, the agent fell back to `t.title ILIKE '%PROJ-1234%'`, got 3 plausible rows, and confidently submitted the wrong count.

**Takeaway:** You cannot prompt-engineer your way around missing relational identity.

---

## Act 3: Controlled A/B Test — Vendor-Agnostic `ExternalReference`

That finding directly answered an open question we had parked back in [ADR-005](../02-architecture/ADR-005-meetingseries-scope.md). Nobody wants vendor-specific columns (`jira_key`, `servicenow_id`, `ado_work_item_id`) littering Docket's schema.

Instead, we mirrored Docket's existing `Label` + `TopicLabel` / `ActionItemLabel` pattern in the spike database only:
- One shared **`external_references`** table (`id`, `system`, `external_key`, `url`, `display_label`, unique on `(system, external_key)`) — external vendor identity is **data, not schema**.
- Two typed junction tables (**`topic_external_references`**, **`action_item_external_references`**) with native foreign keys so relational integrity and ontology graph discovery work automatically, propagating links forward whenever recurring topics/items carry forward.

Incremental compilation in Auto-Ontology finished in **35 seconds** and automatically discovered the three new tables — and gave us one more unexpected lesson:
- Two new queries (`Q1B` listing every finalized meeting for `PROJ-1234`, and `Q1C` rolling up **all** external systems + authoritative open/done commitments) immediately joined `external_references` and returned **exact ground truth (`4` finalized meetings)** on the first try.
- Yet `Q1` verbatim *still* returned `3` until we replaced our **stale pre-`ExternalReference` prose** on `Topic` with certified guidance pointing to `topic_external_references` — at which point **`Q1` flipped cleanly from `3` → exact `4` (`3` actively discussed, `1` skipped)** in 17.6 seconds:

```sql
SELECT
    COUNT(*)                                          AS total_finalized_appearances,
    COUNT(*) FILTER (WHERE t.is_skipped = FALSE)      AS actively_discussed,
    COUNT(*) FILTER (WHERE t.is_skipped = TRUE)       AS skipped
FROM public.external_references er
JOIN public.topic_external_references ter ON ter.external_reference_id = er.id
JOIN public.topics t                      ON t.id = ter.topic_id
JOIN public.minutes m                     ON m.id = t.minutes_id
WHERE m.status      = 'Finalized'
  AND er.system       = 'jira'
  AND er.external_key = 'PROJ-1234'
```

As a final interactive sanity check in Auto-Ontology's Chat UI, I asked the exact question a delivery lead or document analyst would ask on a Monday morning:

> *"I need to prepare a weekly report showing how many defects were fixed each week. Assuming there is an external reference to JIRA for tasks relating to defect fixes, what query do I need to pull the data?"*

It generated a clean `DATE_TRUNC('week', ai.updated_at)` query joining `action_items → action_item_external_references → external_references` (`er.system = 'jira' AND ai.status = 'Done'`), plotted the weekly trend chart, and gave me a vetted query ready to promote straight into Auto-Ontology's **Analysis** library (so future agents and users reuse the exact same SQL instead of reinventing it).

---

## Five Requirements This Spike Proved (Tool-Agnostic)

1. **Two contracts, not one:** Keep [docket-openapi.yaml](../01-spec/docket-openapi.yaml) as the transactional write/workflow contract ([ADR-002](../02-architecture/ADR-002-keeper-docket-split.md)), and add a read-only semantic ontology + MCP plane for enterprise reporting, change management, and QA validation ([ADR-011](../02-architecture/ADR-011-enterprise-consumption-and-semantic-ontology.md)).
2. **Certified semantic building blocks beat brittle SQL views:** One certified ontology rule (`Authoritative Current Commitments`) eliminated two distinct "confident wrong answers" without creating a single Postgres view.
3. **External artifact tracking needs real relational keys:** Vendor-agnostic `ExternalReference` + typed junction tables carried forward with recurring topics/items is a proven v2 schema requirement — free-text `ILIKE` silently undercounts the moment a topic is renamed.
4. **Schema and ontology must evolve as a coupled contract:** Stale ontology descriptions actively misled retrieval even after the right tables existed.
5. **Caller-scoped visibility (RLS or scoped query gateway) is mandatory before production MCP/Copilot rollout:** `Q2` proved how easily an unrestricted analytical agent blends internal PM margin notes (*"14 unbilled discovery hours"*) with customer-facing meeting records.

---

## Packaging the Deliverable (Without Prematurely Starting v2)

One key question after the spike was *how* Docket should ship this — and whether doing so kicks off v2.

The answer turned out to be clean:
- **Do not fork or bundle NVIDIA's runtime repo into Keeper-Docket.** Auto-Ontology is a runtime engine an enterprise deploys from upstream (Docker Compose or Helm), just like PostgreSQL.
- **Ship Docket's certified semantic model as a standalone, portable [Apache Ossie](https://ossie.apache.org/) YAML artifact right next to `docket-openapi.yaml`:** [docs/01-spec/docket-ontology.v1.ossie.yaml](../01-spec/docket-ontology.v1.ossie.yaml) (commit `0ac6bca`). It covers Docket's **unmodified 12-table v1 schema** — zero v1 schema or API changes, zero v2 scope creep — so any organization running v1 can import Docket's certified glossary on Day 1 instead of waiting for UAT dumps or bothering offshore DBAs.
- **v2 starts cleanly later**, behind an approved Intent (`INT-005`), when we promote `ExternalReference`, resolve [ADR-005](../02-architecture/ADR-005-meetingseries-scope.md)'s multi-project engagement topology, add caller-scoped visibility (RLS / scoped gateway), and ship `docket-ontology.v2.ossie.yaml` across both stacks.

---

*Repo: [github.com/jeff-griffith-dev/keeper-docket](https://github.com/jeff-griffith-dev/keeper-docket) · ADR: [ADR-011](../02-architecture/ADR-011-enterprise-consumption-and-semantic-ontology.md) (`dc9dc46`) · v1 Ontology Deliverable: [docket-ontology.v1.ossie.yaml](../01-spec/docket-ontology.v1.ossie.yaml) (`0ac6bca`)*

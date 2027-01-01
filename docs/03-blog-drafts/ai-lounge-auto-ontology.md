# AI Lounge Update: Testing NVIDIA Auto-Ontology Against Keeper / Docket — Stopping "Confident Wrong Answers" Without Brittle SQL Views

Quick follow-up on **Keeper / Docket** as we shift from *"getting commitments into Docket"* to *"how does Docket serve the rest of the enterprise?"*

In my enterprise document generation background, the hardest recurring problem is the **three-silo semantic gap**: the BA knows where a concept lives in the UI, the DBA knows which tables hold the rows, the business process owner knows how workflows mutate state — and nobody can write the query without waiting for UAT sample data. Pre-built SQL views are brittle (they answer yesterday's question), and widening a transactional REST API for ad-hoc reporting bloats the contract.

To see whether a **semantic ontology + MCP** layer is the right enterprise interface for Docket, we ran a live spike with **[NVIDIA Auto-Ontology](https://github.com/NVIDIA/auto-ontology)** (Apache 2.0) against `docket-portable`'s **unmodified 12-table PostgreSQL schema** — powered by **Anthropic `claude-sonnet-4-6`** (via a tiny local proxy) and **local CPU ONNX embeddings (`BAAI/bge-small-en-v1.5`, 384-dim)** on a 4-core laptop.

### What Happened (Before vs. After Certification — Zero SQL Views)
Auto-Ontology's automated `Build` discovered all 9 business Terms and all 3 junction bridge tables cleanly in ~2 minutes. Then we ran 4 real enterprise questions (QA JIRA agenda frequency, Change Order justification, project completion status, and an in-meeting Copilot critical/in-absentia lookup):

- **Before human certification, 3 of 4 came back confidently wrong:**
  - *Project completion:* reported **33.3%** instead of **55.6%** because it filtered `source_action_item_id IS NULL` — reading obsolete `Deferred` root rows instead of the latest finalized leaf in each carry-forward chain.
  - *In-meeting Copilot lookup:* double-counted an unfinalized `Draft` agenda item and falsely flagged its owner as absent (because drafts start with `0` attendees per ADR-010).
  - *QA JIRA agenda count:* returned **3** instead of **4** (`t.title ILIKE '%PROJ-1234%'` missed a carried-forward recurring topic whose title was renamed).
- **After certifying general Docket rules + one reusable ontology SQL attribute (`Authoritative Current Commitments`):**
  - *Project completion* jumped to exact **55.6%** and *In-meeting Copilot* hit exact match — both dynamically composing the same certified ontology rule with **zero database views**.
  - *QA JIRA count* **still failed (`3` instead of `4`)**, even with explicit certified prose warning about renamed topics — proving you can't prompt-engineer around missing relational identity.
- **Controlled A/B test (`ExternalReference`):** Adding one vendor-agnostic `external_references(system, external_key, ...)` table + typed junctions (`topic_external_references`, `action_item_external_references`) in the spike DB and updating the stale `Topic` prose flipped the QA JIRA count cleanly from **`3` → exact `4`** (`3` discussed, `1` skipped) — and made ad-hoc weekly JIRA defect reporting in Chat work on the first try.

### Practical Numbers & What We Shipped
- **Cost:** **$2.52 total** Anthropic spend across the entire day's spike (~700K in / 8K out covering full compilation, incremental compilation, 12+ A/B queries, and interactive Chat). Local CPU embeddings cost **$0.00** (95 catalog rows in ~16s on an i7-7700HQ laptop).
- **Separable v1 deliverable (no v2 scope creep):** Instead of bundling or forking NVIDIA's runtime, we exported and committed a clean, portable **Apache Ossie YAML** ontology covering Docket's unmodified 12-table v1 schema right alongside `docket-openapi.yaml`: [`docs/01-spec/docket-ontology.v1.ossie.yaml`](https://github.com/jeff-griffith-dev/keeper-docket/blob/main/docs/01-spec/docket-ontology.v1.ossie.yaml).
- **What waits for v2:** Promoting vendor-agnostic `ExternalReference`, resolving [ADR-005](https://github.com/jeff-griffith-dev/keeper-docket/blob/main/docs/02-architecture/ADR-005-meetingseries-scope.md)'s multi-project topology, and adding caller-scoped visibility (RLS / scoped query gateway) so internal PM notes never leak into customer-facing Copilot sessions.

- Repo: https://github.com/jeff-griffith-dev/keeper-docket
- ADR: [ADR-011 — Enterprise Consumption Plane, Semantic Ontology Layer, and External References](https://github.com/jeff-griffith-dev/keeper-docket/blob/main/docs/02-architecture/ADR-011-enterprise-consumption-and-semantic-ontology.md)
- Full write-up: *Post 9 — Beyond the REST API: How Does Docket Serve the Enterprise?* (`docs/03-blog-drafts/post-09-enterprise-consumption-and-auto-ontology.md`)

Curious if anyone else here is experimenting with NVIDIA Auto-Ontology, Apache Ossie, or MCP-backed semantic layers over operational databases!

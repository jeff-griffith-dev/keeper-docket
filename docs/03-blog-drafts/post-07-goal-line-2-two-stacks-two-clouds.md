# Goal Line 2: Two Stacks, Two Clouds, One Spec

*Post 7 of the Keeper/Docket series — reviving dead open source with modern AI tools*  
*(Covering commits `1b9a8af`, `f9ba463`, and `59ad959` — see [INT-003-keeper-azure.md](../04-intents/INT-003-keeper-azure.md), [INT-004-docket-portable.md](../04-intents/INT-004-docket-portable.md), and [docs/05-deployment/](../05-deployment/README.md))*

---

Back in February 2026, [ADR-001](../02-architecture/ADR-001-two-stack.md) made a bold claim:

> *A single implementation proves the concept works on one platform. It does not prove the more important claim: that the constraint is no longer implementation speed or platform knowledge — it's the quality of the thinking and the spec.*

Goal Line 1 (`INT-001` and `INT-002`) shipped the product on one working stack: `.NET 9` Docket (`docket-azure`), Python Keeper (`keeper-portable` with Anthropic Claude and Slack), and `keeper-web`.

Goal Line 2 was the stress test of ADR-001. We split it into two intents — build the **Azure-native Keeper** (`INT-003`), then build the **Portable Python Docket** (`INT-004`) — and then **actually deploy both stacks to both clouds** (Azure and AWS) from human-readable installation instructions.

Here is what worked cleanly, what broke when reality showed up, and what the 2×2 matrix proved.

---

## Step 0: Promoting `src/core/` to a True Source of Truth

Before writing a line of C# for the second Keeper, we moved the stack-neutral contracts out of `src/keeper-portable/` and into [src/core/](../../src/core/README.md) where ADR-001 always said they belonged:

- `src/core/prompts/extract_commitments.v1.md`
- `src/core/prompts/extract_commitments.v1.schema.json`
- `src/core/prompts/whats_new.v1.schema.json`
- `src/core/evals/fixtures/` + a multi-target `run_evals.py`

Extending `run_evals.py` with `--target http --url <base-url>` meant **any** Keeper implementation — Python, .NET, local, Azure Container Apps, or AWS EC2 — could be scored against the exact same transcripts and grading rubric without adding a single eval-only endpoint.

---

## Part 1 (`INT-003`): Keeper on the Azure Stack

`src/stack-azure/` (`Keeper.sln`) implements full HTTP parity with `keeper-portable` (`/health`, `/proposals*`, `/whats-new*`, `/watches*`, `/reminders*`) plus an intake-only Microsoft Teams webhook (`POST /api/messages`, per [ADR-008](../02-architecture/ADR-008-channels-vs-keeper-review-boundary.md)):

- **AI orchestration ([ADR-004](../02-architecture/ADR-004-ai-orchestration.md)):** Built directly on GA **Microsoft Agent Framework** (`Microsoft.Agents.AI` `1.29.0` + `Microsoft.Agents.AI.OpenAI` `1.29.0`), wrapping `IChatClient` into `ChatClientAgent` against **Azure AI Foundry (`gpt-4o`)** using the shared `extract_commitments.v1.md` prompt and `ChatResponseFormat.Json`. We never had to pull the Semantic Kernel escape hatch.
- **Teams channel intake:** Deprecated Bot Framework SDK v4 gave way to the GA **Microsoft 365 Agents SDK** (`Microsoft.Agents.Hosting.AspNetCore` `1.10.90`), which maps `POST /api/messages` natively with `System.Text.Json` and fail-closed authorization.
- **Zero UI rewrite:** Pointing `keeper-web`'s `KEEPER_BASE_URL` at `stack-azure` (`:3002`) made all five pages (`/app/attention`, `/app/review`, `/app/series`, `/app/minutes`, `/app/item`) work identically — **31/31** live swap checks + **14/14** live Teams → Foundry → review → commit → What's New checks passed with zero changes to `keeper-web` or `docket-azure`.

### Side-by-Side Live Evals (`src/core/evals/run_evals.py`)

| Fixture | Goal Line 1 (`keeper-portable` / `claude-sonnet-4-6`) | Goal Line 2 (`stack-azure` / Foundry `gpt-4o`) |
|---|---|---|
| `bridge_meeting_1` | Recall `1.0`, Precision `1.0` (`4/4`) | Recall `1.0`, Precision `1.0` (`4/4`) |
| `bridge_meeting_2` | Recall `1.0`, Precision `0.5` (`2/2` expected + 2 status updates) | Recall `1.0`, Precision `1.0` (`2/2`) |
| `date_and_role_edge_cases` | Recall `1.0`, Precision `1.0` (`1/1`, `[]` forbidden) | Recall `1.0`, Precision `1.0` (`1/1`, `[]` forbidden) |

Same prompt. Same schema. Different language, different framework, different LLM vendor — comparable accuracy out of the gate.

---

## Part 2 (`INT-004`): Docket on the Portable Stack

With two Keepers working, Docket still only existed in `.NET 9`. `INT-004` built [src/docket-portable/](../../src/docket-portable/README.md) in **Python / FastAPI / SQLAlchemy 2.0 / Pydantic v2** implementing all **26 OpenAPI paths** from `docket-openapi.yaml`, including every hard domain invariant:

- Contextual participant RBAC (`Moderator`, `Invited`, `Informed`), atomic moderator transfer, and single-moderator guard
- Pre-creation gate (`409 UNRESOLVED_DRAFTS_EXIST` with camelCase `unresolvedMinutes`)
- Mechanical carry-forward of open `Recurring` topics, pinned global notes, labels, and `sourceActionItemId` lineage
- [ADR-006](../02-architecture/ADR-006-open-items-non-recurring-topics-at-finalization.md) *No Item May Disappear* (`Adhoc → Recurring` auto-promotion on defer + `409 UNRESOLVED_ITEMS` blocker at finalization)
- [ADR-007](../02-architecture/ADR-007-user-lookup-and-source-action-item-id.md) `GET /users` filtering, `sourceActionItemId` cycle guard, and series-scoped `/history`
- SQLite in local dev, **PostgreSQL 16** via `psycopg` + `docker-compose.yml` (live-verified against `postgres:16-alpine`)

### The 2×2 Interoperability Matrix (All 4 Cells Verified Live)

| Docket \ Keeper | **Keeper Portable** (Python / Claude / Slack) | **Keeper Azure** (.NET 10 / Agent Framework / Foundry `gpt-4o` / Teams) |
|---|---|---|
| **Docket Azure** (.NET 9 / EF Core / Azure SQL) | ✅ Goal Line 1 (`INT-001`, `INT-002`) | ✅ Full Azure Stack (`INT-003`) |
| **Docket Portable** (Python / FastAPI / PostgreSQL 16) | ✅ Full Portable Stack (`INT-004`) | ✅ Cross-Stack `.NET 10` Keeper → `Python` Docket (`INT-004`) |

Every single cell ran behind the exact same `keeper-web` UI with **zero UI or cross-stack code edits**.

---

## Five Real-World Bugs That Live Testing & Cloud Installs Caught

Building clean specs makes implementation fast; **running real end-to-end tests and real cloud installs** is what finds the sharp edges:

1. **The `.NET 10` runtime split (`ADR-001` & `ADR-004` amended):** `docket-azure` was built on `.NET 9` in February. By December, GA `Microsoft.Agents.AI` `1.29.0` pulled `Microsoft.Extensions.*` `11.0.0`, which dropped `net9.0` in favor of `net10.0`. Targeting `net10.0` for `stack-azure` while leaving `docket-azure` untouched on `net9.0` proved ADR-002's independent-deployment boundary in real life.
2. **Leap-year hallucination caught by strict schema validation:** During live Teams `/api/messages` testing, `gpt-4o` occasionally resolved *"end of month"* in February 2026 to **`2026-02-29`** (2026 is not a leap year!). Our validator rejected it before it could ever become a proposal, and adding `Temperature = 0f` plus a single validation-feedback self-correction turn inside `AzureAgentCommitmentExtractor` made `ChatClientAgent` fix the date cleanly on retry.
3. **Azure AI Foundry `/openai/v1/` endpoint normalization:** Copying the Foundry portal's `/openai/v1/responses` URL straight into `.env` caused `AzureOpenAIClient` to append `/openai/deployments/...` and `404`. Detecting `/openai/v1` and routing through `OpenAIClient` with the normalized `/openai/v1/` base URL fixed it cleanly for both classic Azure OpenAI and Foundry endpoints.
4. **The hidden SQLite-generated EF Core migration (caught on live Azure SQL):** `docket-azure` had 180 passing SQLite tests — all using `EnsureCreatedAsync()`. The moment we ran `dotnet ef database update` against real **Azure SQL Database** in `Production` mode, EF Core 9 threw `PendingModelChangesWarning` because the February `InitialCreate` migration had been generated with SQLite `TEXT`/`INTEGER` column types! Replacing it with a true SQL Server migration (`20261228233215_InitialSqlServer.cs`) made Azure SQL deploy cleanly while keeping all 180 SQLite tests green.
5. **Cloud installation script ergonomics (caught on both Azure and AWS):** Splitting multi-step PowerShell setup docs into separate `.ps1` files drops variables between child scopes (`$DOCKET_INTERNAL_URL`, `$KEEPER_URL`, `$EC2_SG`, `$RDS_SG`), leaving empty env vars on Container Apps and default security groups on EC2/RDS. Updating both [install-azure.md](../05-deployment/install-azure.md) and [install-aws.md](../05-deployment/install-aws.md) to re-query FQDNs and Security Group IDs dynamically fixed it for real-world copy-paste runs.

---

## Both Clouds Are Live

To prove neither stack is "works on my laptop" vaporware, we containerized all five services (verified locally via Docker Desktop) and ran live test installations from our own docs on both clouds:

- **Microsoft Azure ([install-azure.md](../05-deployment/install-azure.md)):** Azure Container Apps (`docket-azure` + `keeper-azure` + `keeper-web`) + Azure Container Registry (`az acr build`) + **Azure SQL Database** + **Azure AI Foundry (`gpt-4o`)**.
- **Amazon Web Services ([install-aws.md](../05-deployment/install-aws.md)):** Amazon EC2 (Ubuntu 24.04 + `docker-compose.portable.yml`) + **Amazon RDS for PostgreSQL 16** (private VPC security group) + **Anthropic Claude (`claude-sonnet-4-6`)**.

### Test Totals Across the Repo
- `src/docket-azure` (.NET 9): **180/180** xUnit tests
- `src/stack-azure` (.NET 10): **26/26** xUnit tests
- `src/keeper-portable` (Python): **18/18** unit tests
- `src/docket-portable` (Python): **12/12** pytest tests + live **PostgreSQL 16** smoke test

---

## The Takeaway

When the domain model, OpenAPI contract, prompts, schemas, and evals come first — and stay genuinely decoupled from any single framework or vendor — porting both halves of a real multi-service AI application across `.NET` and `Python`, `Azure OpenAI` and `Anthropic`, `Azure SQL` and `PostgreSQL`, `Teams` and `Slack`, and `Azure` and `AWS` stops being a rewrite. It becomes verification.

Next session: putting both live deployments through structured testing scenarios and deciding what comes next.

---

*Repo: [github.com/jeff-griffith-dev/keeper-docket](https://github.com/jeff-griffith-dev/keeper-docket) · Commits: `1b9a8af` (`INT-003`), `f9ba463` (`INT-004`), `59ad959` (deployment)*

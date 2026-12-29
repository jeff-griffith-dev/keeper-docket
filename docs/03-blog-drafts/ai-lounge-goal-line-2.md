# AI Lounge Update: Goal Line 2 Complete — Two Tech Stacks, Two Clouds, One Spec

Quick milestone update on the **Keeper / Docket** project (reviving the open-source 4Minitz meeting-minutes concept as a modern AI commitment tracker).

A few months ago I wrote down an architectural bet ([ADR-001](https://github.com/jeff-griffith-dev/keeper-docket/blob/main/docs/02-architecture/ADR-001-two-stack.md)): **with AI-assisted engineering, implementation speed and platform syntax are no longer the bottleneck — the quality of the domain model, specs, and evals is.**

To test that claim for real instead of just talking about it, we built **both** halves of the system twice from the exact same specs, OpenAPI contract, prompts, and eval fixtures — and then deployed both stacks live to **Azure** and **AWS**:

### What's Running Live Today
- **Azure Stack (Azure Container Apps + Azure SQL + Azure AI Foundry):**
  - `docket-azure` (`.NET 9` + EF Core + Azure SQL)
  - `stack-azure` (`.NET 10` + **Microsoft Agent Framework `1.29.0`** + **Microsoft 365 Agents SDK `1.10.90`** for Teams `/api/messages` + Foundry `gpt-4o`)
  - `keeper-web` (single browser UI — unchanged across stacks)
- **Portable Stack (AWS EC2 + Docker Compose + Amazon RDS PostgreSQL 16 + Anthropic Claude):**
  - `docket-portable` (`Python` + FastAPI + SQLAlchemy 2.0 + PostgreSQL 16 — all 26 OpenAPI paths)
  - `keeper-portable` (`Python` + Slack Bolt + `claude-sonnet-4-6`)
  - `keeper-web` (exact same container, zero UI changes)

Every cell of the **2×2 matrix** works live — including `.NET 10` Keeper talking directly to `Python` Docket over the OpenAPI contract.

### Three Practical Lessons Worth Sharing
1. **Strict schema validation beats prompt wishes.** During live testing, `gpt-4o` occasionally resolved *"end of month"* in February 2026 as **`2026-02-29`** (not a leap year!). Strict date validation caught it before staging, and feeding the validation error back into `ChatClientAgent` for a single self-correction retry fixed it cleanly — hitting **1.0 recall / 1.0 precision** across all 3 shared eval fixtures (`src/core/evals/run_evals.py`).
2. **Dev SQLite hides real cloud database assumptions.** Our `.NET` Docket had **180/180** green tests on SQLite (`EnsureCreated`), which hid the fact that the original EF Core migration had SQLite `TEXT`/`INTEGER` types until we ran `dotnet ef database update` against real **Azure SQL**. Always run a real cloud install test!
3. **Specs & evals are the durable asset.** Putting `prompts/` and `evals/` into a shared `src/core/` folder and running the exact same `--target http` eval runner against Claude on Python and `gpt-4o` on .NET Agent Framework let us compare models and stacks apples-to-apples instead of eyeballing outputs.

**Repo & cloud install guides:**
- Repo: https://github.com/jeff-griffith-dev/keeper-docket
- Azure & AWS step-by-step install guides: `docs/05-deployment/`
- Full write-up: *Post 7 — Goal Line 2: Two Stacks, Two Clouds, One Spec* (`docs/03-blog-drafts/post-07-goal-line-2-two-stacks-two-clouds.md`)

Next up: running a deeper set of structured real-world test scenarios across both deployments. Happy to trade notes if anyone else is testing Microsoft Agent Framework / M365 Agents SDK or multi-cloud spec-driven workflows!

# Keeper / Docket

> *"Don't trust me — look at the evidence for yourself."*

---

## What This Is

**Keeper** is a meeting accountability agent for Microsoft Teams and Slack.  
**Docket** is the structured commitment store Keeper writes to — available as a standalone API.

After every meeting, Keeper scans the transcript, extracts who committed to what and by when, files those commitments into Docket, and follows up until each item is closed. No one has to type anything. Nothing gets lost.

Docket is intentionally separate. It has no opinion about where your meetings happen, what tools your clients use, or whether anyone has a Copilot license. It is a structured, queryable, auditable record of commitments — a REST API that any tool can write to and read from.

---

## Why This Exists

In Professional Services, the most expensive moment is the one right after a meeting where someone says *"what did I just agree to doing?"* 

Microsoft Copilot is excellent at summarizing what happened in a meeting. It cannot follow up on what was promised, it cannot reach across organizational boundaries into client meetings, and it cannot give you an auditable record of commitments over time. Keeper and Docket were built for that gap — the space between *"AI took good notes"* and *"everyone actually did what they said they would."*

This project is also a revival and modernization of [4Minitz](https://github.com/4minitz/4minitz), an open source meeting minutes tool that went inactive circa 2022. It had the right data model and the right instincts. It died because the framework aged out and no one had the tools to rebuild it quickly. We do now.

The full story — motivation, decisions, architecture, and implementation — is documented as it happens:

📝 **Blog series:** [keeper-docket.hashnode.dev](https://keeper-docket.hashnode.dev)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────┐
│                      KEEPER                         │
│         The agent. You talk to Keeper.              │
│                                                     │
│  ┌─────────────┐          ┌─────────────────────┐  │
│  │ Teams Stack │          │   Slack Stack        │  │
│  │ .NET 9      │          │   Python / FastAPI   │  │
│  │ Azure Bot   │          │   Slack Bolt SDK     │  │
│  │ Framework   │          │                      │  │
│  │ Azure OpenAI│          │   OpenAI / Ollama    │  │
│  └──────┬──────┘          └──────────┬───────────┘  │
│         │                            │              │
└─────────┼────────────────────────────┼──────────────┘
          │                            │
          └──────────────┬─────────────┘
                         ▼
┌─────────────────────────────────────────────────────┐
│                      DOCKET                         │
│       The record. Docket remembers everything.      │
│                                                     │
│   REST API — MeetingSeries / Minutes /              │
│              Topics / ActionItems / Owners          │
│                                                     │
│   Azure Stack: Azure SQL + EF Core                  │
│   Portable Stack: PostgreSQL                        │
└─────────────────────────────────────────────────────┘
```

Keeper is what you talk to. Docket is what gets written. They are deployed and versioned independently.

---

## Actual Repository Structure

```
keeper-docket/
├── README.md                        ← you are here
├── CHANGELOG.md                     ← what changed and when
├── CLAUDE.md                        ← workflow & engineering rules
├── docs/
│   ├── 00-archaeology/              ← 4Minitz codebase analysis
│   ├── 01-spec/                     ← feature spec, domain model, OpenAPI spec
│   ├── 02-architecture/             ← Architecture Decision Records (ADRs 001–010)
│   ├── 03-blog-drafts/              ← markdown source for blog posts
│   ├── 04-intents/                  ← intents & plans (AI-native SDLC)
│   └── 05-deployment/               ← Azure & AWS cloud installation guides
├── .agents/skills/appwalk/          ← reusable Appwalk multi-persona QA skill & runner
├── src/
│   ├── core/                        ← shared stack-neutral prompts, JSON schemas & multi-target evals
│   ├── docket-azure/                ← .NET 9 Minimal API + EF Core + xUnit (185 tests)
│   ├── docket-portable/             ← Python FastAPI + SQLAlchemy 2.0 (SQLite/PostgreSQL, 13 pytest)
│   ├── keeper-portable/             ← Python Slack Bolt + Flask + Anthropic API agent (18 tests)
│   ├── keeper-web/                  ← Flask proxy + responsive HTML/HTMX browser review console
│   └── stack-azure/                 ← .NET 10 Microsoft Agent Framework + M365 Agents SDK (26 tests)
└── archive/
    └── 4minitz-reference/           ← preserved reference from original project
```

---

## Current Status

| Component | Status | Notes |
|---|---|---|
| Repo structure & archaeology | ✅ Complete | 4Minitz reviewed and documented |
| Specs & ADRs (001–010) | ✅ Up to date | Amended 2026-12-30 (ADR-009 post-finalization completion, ADR-010 attendance gate & sync) |
| Docket REST API (`src/docket-azure`) | ✅ Ready | 185/185 tests passing; ADR-006/007/009/010 invariants, dev `X-Dev-User-Id` |
| Keeper — Portable (`src/keeper-portable`) | ✅ Ready | 18/18 unit tests + live evals passing (`claude-sonnet-4-6`); staging + deterministic `/whats-new` briefing API |
| `keeper-web` (`src/keeper-web`) | ✅ Ready | Responsive mobile/tablet drawer, in-page modals, "What's New" (`/app/attention`), Watch/Remind, attendance & date controls, `/app/review`; verified clean on 7-persona Appwalk QA sweep |
| Keeper — Azure Stack (`src/stack-azure`) | ✅ Ready | .NET 10 + Microsoft Agent Framework (`1.29.0`) + M365 Agents SDK (`1.10.90`); 26/26 tests, live Foundry `gpt-4o` evals (`1.0`/`1.0`), and 45/45 live swap & Teams→Commit E2E checks passing |
| Docket — Portable (`src/docket-portable`) | ✅ Ready | Python FastAPI + SQLAlchemy 2.0; all 26 OpenAPI paths, 13/13 pytest, ADR-009/010 parity, live PostgreSQL 16 verified, 2×2 stack interop E2E passing |

**Quick start:** run `.\start-dev.ps1` on Windows — see [RUNNING.md](RUNNING.md) for local setup, tests, and troubleshooting, or **[docs/05-deployment/](docs/05-deployment/README.md)** for step-by-step **[Azure](docs/05-deployment/install-azure.md)** and **[AWS](docs/05-deployment/install-aws.md)** cloud installation instructions.

This table reflects what actually exists in this repository right now. It is updated with each milestone. If something says pending, it does not exist yet.

---

## Two Goal Lines (and Two Stacks)

- **Goal Line 1 (✅ Complete):** Finish a working, tested product on **one stack** first (`docket-azure` + `keeper-portable` + `keeper-web`), with stack-neutral specs, prompts, and evals.
- **Goal Line 2 (✅ Complete):** Build the second stack (`stack-azure` Keeper in `.NET 10` + `docket-portable` Docket in Python/PostgreSQL) from the exact same specs, OpenAPI contract, and evals — verified live across all 4 cells of the 2×2 stack matrix with zero `keeper-web` UI changes.

| | Target Azure Stack | Target Portable Stack |
|---|---|---|
| Language | C# / .NET 9 (`docket-azure`) & .NET 10 (`stack-azure`) | Python 3.12+ |
| Channel interface | Microsoft 365 Agents SDK → Teams (`POST /api/messages`) | Slack Bolt SDK (`POST /slack/events`) |
| AI layer | Microsoft Agent Framework (`1.29.0`) + Azure OpenAI (ADR-004) | Anthropic API (currently implemented) |
| Database | Azure SQL + EF Core (SQLite in dev) | PostgreSQL |
| Review surface | Keeper (`keeper-web`) | Keeper (`keeper-web`) |

See [ADR-001](docs/02-architecture/ADR-001-two-stack.md) and [ADR-008](docs/02-architecture/ADR-008-channels-vs-keeper-review-boundary.md).

---

## Relationship to Copilot and Existing Tools

Docket is designed to receive data from any source — including Copilot. If your organization uses Microsoft Copilot for meeting summaries, Keeper can consume that output and give it a backbone: structured records, ownership, due dates, and follow-up. Organizations that later want deeper integration can migrate to Keeper's native transcript processing without losing their Docket history.

This is not a competitor to Copilot. It is the accountability layer that Copilot does not provide.

---

## Following Along

The blog series documents every decision, dead end, and working implementation as it happens. Each post links to the specific commit that represents its "as of" state — you can check out that commit and see exactly what existed when each post was written.

📝 [keeper-docket.hashnode.dev](https://keeper-docket.hashnode.dev)  
🐙 [github.com/jeff-griffith-dev/keeper-docket](https://github.com/jeff-griffith-dev/keeper-docket)

---

## License

MIT — fork it, learn from it, build on it.

# AI Lounge Update: Persona-Driven AI QA with Appwalk Caught 13 Real Bugs (and 2 Domain Model Gaps)

Quick follow-up on **Keeper / Docket** after deploying both stacks live to Azure and AWS:

We had **236 passing automated tests** across our `.NET` and `Python` backends, but zero automated browser tests on `keeper-web`. After spotting **[Appwalk](https://appwalk.dev)** (`@kubstack/appwalk` — an open-source, MIT-licensed tool that sends specialized AI personas through a web app in Playwright and exports verified tests), its creator ran a **7-persona sweep** (`noah`, `audrey`, `theo`, `tara`, `mia`, `kai`, `freddie`) against our live Azure demo — **773 requests in 20 minutes**.

The report was eye-opening: **8 confirmed problems and 13 real issues total** that our unit tests and manual happy-path clicks completely missed:

- **Sneaky UI/logic bugs:** `+1d` snooze on a future reminder moved it *backward* (counted from today instead of the reminder date); `What's New` used server UTC while item pages used browser local time; a racy `setTimeout(..., 500)` randomly left series counts stuck on `—`; deferred items were counted as `"resolved"`; double-clicking *Add note* saved duplicate notes; fixed `220px` sidebar crushed mobile layouts; rows weren't keyboard-navigable.
- **Two genuine domain-model blind spots** that became new ADRs (implemented identically in both `.NET 9` and `Python` Docket stacks):
  1. **[ADR-009](https://github.com/jeff-griffith-dev/keeper-docket/blob/main/docs/02-architecture/ADR-009-post-finalization-task-completion.md) — Post-Finalization Task Completion:** Finalizing minutes freezes *task definitions*, not task execution. Status-only `Open → Done` is now allowed between meetings while edits/deferrals remain locked (`409 MINUTES_FINALIZED`).
  2. **[ADR-010](https://github.com/jeff-griffith-dev/keeper-docket/blob/main/docs/02-architecture/ADR-010-attendance-finalization-gate-and-in-absentia-sync.md) — Attendance Gate & Bidirectional `assignedInAbsentia` Sync:** Matching 4Minitz's pre-meeting agenda workflow, drafts start at `0 attending`, attendance toggles sync `assignedInAbsentia` in both directions (late-comers and early departures), and finalizing with `0` attendees is blocked (`409 NO_ATTENDEES`).

### What We Changed & Re-Test Results
- Fixed all 13 findings across both Docket stacks and `keeper-web` (including a collapsible `<= 900px` mobile drawer, replacing every `window.prompt()`/`confirm()` with a shared in-page modal + inline date picker, and adding Draft `✎ change date` and `Cancel / Abandon` reason display).
- Built a reusable workspace skill (`.agents/skills/appwalk/`) with a PowerShell runner that health-checks the stack, backs up SQLite dev DBs, and runs the 7-persona sweep while blocking live LLM extraction endpoints.
- **Re-run results:** **0 confirmed problems**, **0 real bugs** across 635 requests / 42 endpoints, and **9 replay-confirmed Playwright tests** — with total Claude API cost across the entire day of iterative runs plus the full 7-persona sweep coming to **$3.79** (4.2M in / 40K out on `claude-sonnet-4-6`, with 3.7M cached read tokens — a **99.8% cache hit ratio**).

**Takeaway:** AI persona QA isn't magic (you still triage false alarms — e.g., `theo` misread a future `🔔` reminder chip as an overdue due date), but at under $4 for a full day of multi-persona runs, prompt caching makes it remarkably practical for catching timezone drift, focus traps, count mismatches, and workflow dead ends that unit tests never see.

- Repo: https://github.com/jeff-griffith-dev/keeper-docket
- Full write-up: *Post 8 — When 236 Passing Tests Still Miss 13 Real Bugs* (`docs/03-blog-drafts/post-08-persona-qa-with-appwalk.md`)
- Appwalk: https://appwalk.dev

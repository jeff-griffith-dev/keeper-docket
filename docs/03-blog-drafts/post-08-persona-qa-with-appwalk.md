# When 236 Passing Tests Still Miss 13 Real Bugs: Persona-Driven QA with Appwalk

*Post 8 of the Keeper/Docket series — reviving dead open source with modern AI tools*  
*(Covering [ADR-009](../02-architecture/ADR-009-post-finalization-task-completion.md), [ADR-010](../02-architecture/ADR-010-attendance-finalization-gate-and-in-absentia-sync.md), `keeper-web` QA hardening, and the new [Appwalk skill](../../.agents/skills/appwalk/SKILL.md))*

---

At the end of [Post 7](./post-07-goal-line-2-two-stacks-two-clouds.md), Keeper/Docket was running live on both Azure and AWS with **236 passing automated tests** across four backend services (`docket-azure`, `docket-portable`, `keeper-portable`, `stack-azure`) plus shared extraction evals.

There was one glaring blind spot: **`keeper-web`** (our five-page vanilla HTML/JS console) had zero automated browser tests. Every UI verification up to that point had been happy-path manual clicking.

Then I came across **[Appwalk](https://appwalk.dev)** (`@kubstack/appwalk`), an open-source, MIT-licensed CLI tool built by Jakub Mareš that sends specialized AI personas through a running web application in Playwright, logs repro steps and reports, and exports verified Playwright regression tests. After chatting with Jakub, he pointed **7 Appwalk personas** at our live Azure Container Apps deployment — **773 requests across 68 endpoints in 20 minutes** — and sent back a replay-verified report.

It was humbling in the best possible way. **Almost every single issue it found was real.**

---

## What 7 Specialized Personas Found That Unit Tests Missed

A single happy-path walkthrough barely scratches a UI. What made Appwalk genuinely useful was splitting exploration across distinct adversarial and accessibility personas:

| Persona | Focus | What It Caught in `keeper-web` |
|---|---|---|
| **Tara** (Tweaker) | State propagation | Finalized meetings blocked marking open items **Done** (`409 MINUTES_FINALIZED`), dumping raw JSON in *My Commitments* |
| **Theo** (Timekeeper) | Dates & timezones | `+1d` on a Jan 6 reminder moved it **backward** to Dec 31 (counted from today instead of the reminder date); `What's New` used server UTC while `item.html` used browser local time; `T12:00:00Z` shifted Auckland meeting dates by a day; done items kept active reminders & red `"overdue"` text |
| **Audrey** (Auditor) | Counts & math | Deferred/carried items were lumped under `"resolved"`, making a meeting with 5 carried-forward items claim `0 open, 5 resolved`; finished items still offered `done`/`defer` |
| **Mia** (Mobile) | Phone & tablet layout | The fixed `220px` sidebar crushed item and series names off-screen on 393px/402px phones (`item.html` overflowed to `666px`); row action buttons were hover-only (`opacity: 0`) and invisible on touch screens |
| **Kai** (Keyboard-only) | Tab / Enter / Escape | Series rows, topics, and commitment rows weren't keyboard-focusable; closing modals dropped keyboard focus |
| **Freddie** (Form Breaker) | Bad inputs & rapid clicks | Double-clicking **Add note** saved duplicate undeletable notes; past reminder dates (`2020`) were accepted and displayed without a year (`Jan 1`); non-ISO due dates (`30.12.2026`) were silently dropped; hitting Cancel in the date prompt still created the item |
| **Noah** (Newcomer) | Direct first-time use | Self-added items showed up as *"Assigned while you were absent"* (`0 attending`, no UI control to record attendance); topics collapsed right after adding an item; series counts occasionally stayed stuck on `—` due to a racy `setTimeout(loadAllMinutesCounts, 500)` |

Plus a pile of paper cuts: `next →` hardcoded `disabled`, abandoned meetings announcing *"This meeting is finalized."*, sidebar `+ New Series` ignoring the intent on other pages, and native `window.prompt()` / `window.confirm()` dialogs breaking both mobile UX and automated keyboard testing.

---

## Two "UI Bugs" Turned Out to Be Domain Model Gaps

The best QA reports don't just point at broken CSS — they force you to question your domain assumptions. Two of Appwalk's top findings led directly to new Architecture Decision Records, implemented identically across **both** `.NET 9` (`docket-azure`) and `Python` (`docket-portable`) to preserve [ADR-001](../02-architecture/ADR-001-two-stack.md) parity:

### 1. [ADR-009: Post-Finalization Task Completion](../02-architecture/ADR-009-post-finalization-task-completion.md)
*Why did marking a task Done fail after finalizing the meeting?*

Because `ActionItem` hangs directly off `Topic → Minutes`, `PATCH /action-items/{id}` had a blanket `minutes.EnsureEditable()` guard at the top of the endpoint. That accidentally conflated **meeting-record immutability** with **task lifecycle**:

> Finalizing the minutes freezes *what was agreed* (the commitment's title, due date, priority, scope, and deferrals). It does **not** mean the work stopped — tasks are supposed to be completed *between* meetings.

Docket already separated meeting record from post-meeting progress for notes (`Meeting` vs. `PostMeeting` phase) and carry-forward (`Open → Deferred`). Under **ADR-009**, `PATCH /action-items/{id}` on a `Finalized` meeting now allows a **status-only `Open → Done`** transition while keeping every definition edit and `defer`/`reopen` locked (`409 MINUTES_FINALIZED`), and keeping historical carried-forward copies (`Deferred`) protected (`409 INVALID_STATUS_TRANSITION`).

### 2. [ADR-010: Attendance Finalization Gate & Bidirectional `assignedInAbsentia` Sync](../02-architecture/ADR-010-attendance-finalization-gate-and-in-absentia-sync.md)
*Why were my own newly added items flagged "Assigned while you were absent"?*

Going back to 4Minitz's roots clarified the real workflow immediately: a draft Minutes record is created **before** the meeting as an agenda and emailed to expected participants. So starting at **`0 attending`** is right — *not* a bug. What was missing were three concrete rules:

1. **Clickable attendance toggles on Draft meetings:** Docket already had `POST /minutes/{id}/attendees` and `DELETE /minutes/{id}/attendees/{userId}`; `keeper-web` just rendered the pills as static spans. Now they toggle attendance in one click.
2. **Bidirectional `assignedInAbsentia` sync:** Recording someone as present clears `assignedInAbsentia = false` on all items they own in that draft; removing them (e.g., if they left early and tasks changed afterward) flips `assignedInAbsentia = true`.
3. **Minimum-attendee finalization gate (`409 NO_ATTENDEES`):** A meeting nobody attended cannot be finalized — if it didn't happen, the moderator uses **Cancel / Abandon** (now clearly labeled, with `abandonmentNote` displayed on the read-only abandoned record). And if the meeting merely moved, Draft minutes now expose a **`✎ change date`** button wired to Docket's existing `PATCH /minutes/{id}`.

---

## Killing Every `window.prompt()` and Making `keeper-web` Mobile-Ready

While fixing the rest of the list (timezone-safe local dates with `?today=` passed to `/keeper/whats-new`, `max(today, remindOn)` snooze math, chaining series count loads instead of `setTimeout(..., 500)`, separating `done` vs. `deferred` counts, double-click submit guards, keyboard `Tab`/`Enter` rows + focus restoration, and auto-dismissing reminders on completion), two structural upgrades paid off immediately:

1. **Zero native browser dialogs:** Replaced the inline due-date `prompt()` in `minutes.html` with a real inline `<input type="date">` beside `Add action item…`, and added a lightweight shared accessible modal (`KeeperUser.openDialog`) in [keeper-user.js](../../src/keeper-web/src/static/keeper-user.js) to replace every remaining `window.prompt()` and `window.confirm()` across all five pages (`+ New Series`, `+ meeting`, `+ Add topic`, `✎ change date`, `Finalize`, `Cancel / Abandon`, `Archive`, `Mark done`).
2. **Mobile & portrait-tablet responsive layout (`<= 900px`):** Added a collapsible slide-out navigation drawer (`☰`) in `keeper-user.js`, switched `.shell` to `minmax(0, 1fr)` so long breadcrumbs never blow out viewport width, wrapped multi-column rows into readable stacked cards, and verified zero horizontal overflow with headless Playwright across `393×852`, `402×874`, `820×1180`, and `1280×800`.

---

## Turning Appwalk Into a Reusable Workspace Skill — and Re-Running the Sweep

To make persona QA repeatable before every release, we packaged it as a checked-in workspace skill at [.agents/skills/appwalk/](../../.agents/skills/appwalk/SKILL.md) with:
- A curated 7-persona YAML config ([keeper-qa.config.yaml](../../.agents/skills/appwalk/examples/keeper-qa.config.yaml)) that blocks `POST /keeper/proposals` by default (preventing extra Keeper extraction calls during UI sweeps)
- A Windows PowerShell runner ([run-keeper-appwalk.ps1](../../.agents/skills/appwalk/scripts/run-keeper-appwalk.ps1)) that checks all three services, backs up SQLite dev DBs (`-BackupDb`), loads `ANTHROPIC_API_KEY`, and keeps reports outside the git working tree

### Before vs. After (Full 7-Persona Sweep)

| Metric | Initial 7-Persona Run | Post-Fix 7-Persona Re-Run |
|---|---|---|
| Requests / Endpoints | 773 requests / 68 endpoints | 635 requests / 42 endpoints |
| **Confirmed problems** | **8** | **0** |
| **Real bugs found** | **13** | **0** |
| Replay-confirmed Playwright tests | 11 (mostly failing bug repros) | **9 passing regression tests** |
| Claude API cost (full day of iterative runs + 7-persona sweep) | — | **~$3.79** (4.2M in / 40K out on `claude-sonnet-4-6`; 3.7M cached read tokens, 99.8% cache hit ratio) |

Every persona that had lit up red before — **Mia** (phone & tablet layout), **Kai** (keyboard-only across all pages), **Freddie** (past reminder dates, double-clicks, HTML safety), **Audrey** (cross-view counts), **Noah** (end-to-end item/note/reminder), and **Tara** (finalization & carry-forward) — came back **completely clean**.

### An Honest Takeaway on AI QA Tools
Appwalk didn't replace human judgment — and that's fine. In the re-run, **Theo** confirmed `+1d`/`+3d` snoozing and cross-page dates worked, yet still raised 3 "suspected" false positives because it misread a `🔔 Jan 5, 2027` *reminder* chip and an `origin: Feb 27` pill as item due dates. Spending two minutes reading `report.json` separated false alarms from real bugs immediately.

For less than four dollars across an entire day of testing (thanks to a **99.8% prompt cache hit ratio** across 4.2M input tokens), persona-driven exploratory testing caught timezone drift, backward snoozing, racy timers, double-submit duplicates, accessibility traps, and two genuine domain-model blind spots that 236 unit tests never saw. That's a permanent part of the toolkit now.

---

*Repo: [github.com/jeff-griffith-dev/keeper-docket](https://github.com/jeff-griffith-dev/keeper-docket) · Appwalk: [appwalk.dev](https://appwalk.dev) · ADRs: [ADR-009](../02-architecture/ADR-009-post-finalization-task-completion.md), [ADR-010](../02-architecture/ADR-010-attendance-finalization-gate-and-in-absentia-sync.md)*

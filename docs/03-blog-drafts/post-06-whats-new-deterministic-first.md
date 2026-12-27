# Designing "What's New": Why We Built a Deterministic Daily Start Before Adding Agency

*Post 6 of the Keeper/Docket series — reviving dead open source with modern AI tools*
*(As of commit `2746bd6` — see [INT-002-whats-new.md](../04-intents/INT-002-whats-new.md) and [INT-002-plan.md](../04-intents/INT-002-plan.md))*

---

Getting commitments *into* Docket was only half the problem.

Once `INT-001` was working — transcripts staged without writing prematurely, owners resolved to real users, evidence quotes attached, and no deferred item allowed to vanish — a different question showed up the very next morning:

> *"What changed since I last looked, what needs my attention today, and what am I waiting on so my own work doesn't slip?"*

That's the **"What's New"** feature set (`INT-002`). On paper it sounds like an obvious place to wire up a chatty AI morning briefing. Instead, we deliberately built it **without a single LLM call**.

Here's why — and what actually happened when we built it.

## Scoping It Around "Me", Not Management Surveillance

When you start designing a daily briefing for a commitment tracker, scope creeps fast. It's easy to drift into a manager dashboard: rollups across every direct report, automated nagging messages to teammates who missed a deadline, auto-collected lists of everyone else's overdue work.

We cut all of that out on purpose.

**"What's New" is for *me* — the Keeper user.** It evolved `/app/attention` (which was always meant to be the Daily Start page) around five focused questions:

1. **What's actually new since I last checked?** Newly assigned commitments, items assigned to me *in absentia* from meetings I missed, carried-forward items, new notes added by someone else, status changes on items I'm watching, and transcripts waiting in `/app/review`. One click on **Mark caught up** advances my personal watermark.
2. **What did I remind myself to check today?** Lightweight personal self-reminders (*"check on this Thursday"*, snooze `+1d`/`+3d`, dismiss) — strictly for me, never nudging other people.
3. **What proposals are sitting in the review queue?** Links straight to `/app/review?id=...` so a Slack transcript doesn't quietly go stale.
4. **What are my open commitments right now?** Grouped by strict local date (`Overdue`, `Due today`, `Due this week`, `On track`, `No due date`) with inline Done, Defer, Note, and Remind actions.
5. **What am I following up on so I can do my own job?** Sometimes my deliverable depends on Joe finishing his print proofs. Rather than auto-dumping other people's items onto my start page (which gets noisy fast), we added an explicit **☆ Watch / ★ Watching** toggle on `/app/item` and `/app/minutes`. If Joe marks that item `Done` or someone adds a note, it surfaces in my *New Since Last Check* feed.

Quiet by default. Loud only when something genuinely affects my work.

## Deterministic First, Agentic Second

The temptation in an AI project is to use an LLM for everything. *"Keeper, what's up today?"* feels like a prompt.

It isn't — at least not at the data layer.

Counting overdue items, comparing timestamps against a `lastCheckedAt` watermark, flagging `assignedInAbsentia`, checking whether a watched item flipped from `Open` to `Done`, and computing local calendar dates are **deterministic jobs**. Handing them to an LLM adds latency, cost, and subtle date/counting errors to the page you open first thing every morning.

So we split the problem cleanly:
- **Now (`INT-002`):** A purely deterministic briefing aggregator (`src/keeper-portable/src/keeper/briefing.py`) behind `GET /whats-new`, pinned to a stack-neutral JSON contract ([whats_new.v1.schema.json](../../src/keeper-portable/prompts/whats_new.v1.schema.json)).
- **Later:** When we add agentic abilities (Slack/Teams `"@Keeper what's up today?"`, conversational Q&A, prose summaries), the agent doesn't scrape raw Docket endpoints and guess — it calls this exact deterministic briefing contract and reasons over verified facts.
- **Goal Line 2 (next up):** Because the contract is stack-neutral JSON, the second tech stack can implement and test against the exact same `whats_new.v1` schema.

## Keeping Docket's Schema Clean (ADR-002 in Practice)

A quiet architectural test of any new Keeper feature is: *did we pollute Docket?*

Personal watermarks (`last_checked_at`), personal self-reminders, and watched-item bookmarks are **Keeper workflow state**, not meeting minutes. None of them belong in Docket's permanent record. All three live in Keeper's local SQLite store (`keeper-staging.db`) alongside staged proposals, surviving restarts with zero Docket schema changes and zero Keeper-specific Docket endpoints.

The one small change we *did* make in Docket paid off immediately: **real dev identities**. Previously, `StubCurrentUserService` hardcoded every request to `Dev User (Stub)` (`00000000-...-0001`), which meant switching to real transcript participants like *Jeff* or *Priya* returned `403` on `/users/{id}/open-items`. Adding an optional `X-Dev-User-Id` header override — strictly gated to `Development` and `Testing` environments — plus a compact **`as <User>`** switcher in `keeper-web`'s topbar let us test the real multi-user experience end to end without weakening production auth.

## What Tests and Real Eyeballs Caught

Building in small steps with real verification caught three things a quick "looks good" would have missed:

1. **Flask's hidden `/static` shadow:** Adding a shared `src/keeper-web/src/static/keeper-user.js` helper looked trivial — until the Flask smoke test returned `404` on `/static/keeper-user.js` because Flask registers its own default `/static` folder ahead of custom routes. One argument (`Flask(__name__, static_folder=None)`) fixed it before a browser ever hit it.
2. **Leftover inverted priorities:** Back in `INT-001` we fixed Keeper's extraction prompt from the old inverted `1=Low…4=Critical` scale to Docket's real `1=Critical…5=Minimal`. Auditing the web pages during `INT-002` turned up the old `{4:'CRIT', 3:'HIGH', 2:'MED', 1:'LOW'}` map still sitting in `attention.html`, `item.html`, and `minutes.html`. Centralizing `priorityMeta()` in `keeper-user.js` killed all three in one shot.
3. **Daytime-lighting contrast:** Everything looked sleek in a dim room — until I actually opened **What's New** in normal daytime lighting and couldn't read the header date, the five summary tile labels, the item counts, or the *in absentia* timestamps. Every single one was styled with `--text-muted: #555a66` (~2.7:1 contrast on `#16181c`). Lifting `--text-muted` to `#8f97a4` and `--text-secondary` to `#b0b7c3` across all five pages fixed readability without losing the dark IBM Plex aesthetic.

## The Evidence (`2746bd6`)

Everything followed the repo's **intent → plan → build → record** chain:

- **Intent & Plan:** [INT-002-whats-new.md](../04-intents/INT-002-whats-new.md) · [INT-002-plan.md](../04-intents/INT-002-plan.md)
- **Docket (`src/docket-azure`):** **180/180** xUnit tests passing (4 new tests in `DevIdentityTests.cs`)
- **Keeper (`src/keeper-portable`):** **18/18** Python unit tests passing (including .NET 7-digit ISO timestamp parsing, local-date urgency buckets, restart persistence, and graceful `403` degradation on watched items)
- **Live full-stack E2E (`keeper-web` → `Keeper` → `Docket`):** **35/35** checks passing across real user identities (*Jeff Griffith* and *Priya Patel*) — verifying `assignedInAbsentia` surfacing, *Mark caught up*, cross-user `new_note`, explicit Watch + due-today personal reminder, and `watched_status_change` when Priya completed her item

With capture (`INT-001`) and the Daily Start briefing (`INT-002`) both working and verified on the primary stack, the major feature set is in place.

Next up: **Goal Line 2** — building the second stack from the exact same OpenAPI spec, extraction evals, and `whats_new.v1` contract to put the original *"problem and spec first, tools second"* thesis to the test.

---

*Repo: [github.com/jeff-griffith-dev/keeper-docket](https://github.com/jeff-griffith-dev/keeper-docket) · Commit: `2746bd6`*

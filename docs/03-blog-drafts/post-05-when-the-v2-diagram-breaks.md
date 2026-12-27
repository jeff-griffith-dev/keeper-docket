# When a Clean v2 Diagram Hits Real Agency Delivery

*Post 5 of the Keeper/Docket series — reviving dead open source with modern AI tools*

---

Once Goal Line 1 was running end to end, I went back and re-read [ADR-005](../02-architecture/ADR-005-meetingseries-scope.md) — the decision record we wrote back in February on `MeetingSeries` scope and engagement-level grouping.

On paper, ADR-005 looked tidy. A `MeetingSeries` maps to one recurring calendar event. Since a Professional Services engagement involves several parallel series (steering committee, weekly status, standup, integration review), v2 would add an `Engagement` entity above `MeetingSeries` with a nullable foreign key:

```
Engagement (1) ──< MeetingSeries (N)
```

Simple. Clean. Flat. Easy to query.

And then I actually walked through how real projects run.

## The Four-Party Scenario

Consider a completely ordinary agency setup:

An **end customer** hires a **print vendor**, who sells design services and contracts the design work out to a **design vendor** (the company running Keeper/Docket), who assigns a **worker** — an employee or contractor — to do the work.

That worker isn't dedicated to one project. Assume **four active projects**, each with a **different vendor project manager (PM)** and a **different customer**. A worker can easily spend **up to 25% of their week** just sitting in project meetings.

Now list the meetings that actually happen:

1. **End customer ↔ print vendor** — external only; Keeper never sees it.
2. **Full weekly project meeting** — all four parties, single project.
3. **Customer "internal only" weekly** — customer and vendor PM, single project. **Tasks are routinely assigned to the absent worker.**
4. **Vendor PM-only weekly** — all vendor PMs covering **all projects** at once. Handles loading and progress. **Tasks are routinely assigned to absent workers.**
5. **PM ↔ worker weekly (status)** — covers **all projects shared by that PM and worker**. Status only, little technical depth.
6. **PM ↔ worker weekly (technical)** — single project, cross-functional technical discussion.
7. **Daily standup** — technical staff only, tracked in a **backlog manager** like Jira, *not* in Docket.

## What Broke Immediately

Hold that seven-row table up against the neat 1:N diagram from February, and three assumptions collapse on contact.

### 1. A 1:N `MeetingSeries.EngagementId` foreign key cannot represent reality

Meetings **#4** (PM-only across all projects) and **#5** (PM + worker across all shared projects) are **multi-project series**. A single `Minutes` record discusses Project A, Project B, and Project C back to back.

Meanwhile, a single project shows up across Meetings **#2, #3, #4, #5, and #6**.

That isn't a 1:N hierarchy. It isn't even just many-to-many between `MeetingSeries` and `Engagement`. Inside Meetings #4 and #5, the **Topic or ActionItem** is the level that actually belongs to a specific project — not the meeting series as a whole.

If you force a single `EngagementId` onto `MeetingSeries`, the model lies the moment you track a PM-only meeting or a 1:1 status meeting.

### 2. `assignedInAbsentia` isn't an edge case — it's core

In February, we added `assignedInAbsentia` as a thoughtful boolean flag on `ActionItem` — basically a polite heads-up for the occasional time someone volunteered a teammate who happened to be out sick.

In real delivery, **Meetings #3 and #4 assign tasks to absent workers every single week by design.**

And that creates a subtle tension with Docket's current authorization rule: right now, you can only assign an action item to someone who is already a `Moderator` or `Invited` participant on that `MeetingSeries`. That works when everyone attends the same series — it gets awkward fast when the meeting is intentionally PM-only or customer-facing and you don't want absent workers receiving the full minutes email or seeing internal loading conversations.

### 3. The line between Docket and Jira: *what* vs. *how*

Meeting #7 exposed the sharpest boundary of the entire project.

Teams run daily standups in Jira (or another backlog manager). Agile workflows spawn engineering subtasks during standups that have no business cluttering a management commitment record. Yet despite trying to follow Agile, customers and PMs still assign work verbally in Meetings #2, #3, and #4 — and the worker still has to put those into Jira and explicitly accept them onto a committed sprint.

That draws a crystal-clear product line:

> **Docket is a manager's tool that is aware of *what* workers do, not *how* they do it.**

That single sentence rules out a bad feature immediately: **we should not mirror all of Jira into Docket, and we should not push every Docket action item into Jira.**

Not every commitment belongs in a backlog manager (*"send the proof to the client by Friday"* doesn't need a sprint story). And not every sprint subtask belongs in Docket. What belongs at the boundary is a **selective, explicit handoff** — a way for a subset of Docket commitments to cross into a backlog manager, be accepted by the worker onto a sprint, and keep a lightweight reference/status link without cloning execution details back into Docket.

## Why We Stopped at a Discovery Note

When an architectural assumption breaks this cleanly, the engineering instinct is to immediately redesign the schema: add an M:N join table, add project tags on topics, invent a `BacklogLink` entity, build a Jira adapter, add a `proposed → accepted` state machine for absent assignments.

We didn't touch a single line of code.

Instead, we added a **`2026-12-27` Discovery Note** to [ADR-005](../02-architecture/ADR-005-meetingseries-scope.md) and left the v1 schema alone.

Why? Because these are no longer coding questions — they are **product questions that cannot be answered honestly without user feedback**:

- When a task is assigned to an absent worker in Meeting #3 or #4, who owns the due date — provisional from the PM until accepted, or confirmed by the worker?
- How do confidentiality boundaries work between Meeting #3 (customer-facing) and Meeting #4 (internal PM loading) when both reference the same project and worker?
- For a worker juggling four projects and four PMs, what should their primary view actually be — one inbox of commitments awaiting acceptance and status across all PMs?
- Which commitments cross into Jira versus stay purely in Docket, and how lightweight should that reference link be?
- How often do real cross-series handoffs happen in practice — enough to justify new schema, or can lightweight conventions cover most of it?

## Where This Leaves the Roadmap

Writing that note also clarified the order of operations for the rest of the project:

1. **Finish the core single-stack workflow first** (next up: *"What's New"* — *"Keeper, what's up today?"* and follow-up reminders).
2. **Build the second stack after the major feature set is in place**, so we're proving stack independence once against a complete spec instead of porting every change twice.
3. **Revisit ADR-005's v2 schema only after real user feedback** from PMs and workers actually running meetings through it.

The easiest mistake in AI-assisted development is letting speed talk you into building the wrong data model twice as fast. Stopping to sketch the real four-party workflow took ten minutes — and saved us from shipping a neat, wrong 1:N foreign key we'd have to undo the first week a real agency touched it.

---

*Next: [Post 6 — "Keeper, What's Up Today?" — Moving From Capture to Follow-Up]*

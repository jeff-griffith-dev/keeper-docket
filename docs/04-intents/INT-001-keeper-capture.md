# INT-001: Keeper capture. A transcript becomes confirmed commitments in Docket

**Status:** Draft. Needs Jeff's words and approval
**Originator:** Jeff Griffith
**Drafted:** 2026-09-21 (skeleton and evidence by Claude; the answers are Jeff's)
**Stacks:** keeper-portable (Slack) first. See Q8.

> How to use this draft: sections marked ✍️ are for Jeff to write in his own words.
> Sections marked 🔎 are evidence Claude pulled from the repo. Correct them if they're wrong.
> Resolve the Open Questions before asking for a plan.

---

## 1. Problem ✍️
*One paragraph: what goes wrong today, for whom? (Post 1 has a good version.)*

> _Jeff: write this._

## 2. Why the first attempt stalled 🔎
The Slack Keeper (Feb 26–27) worked end to end in under an hour, then turned into a hand-test-and-rework loop. Reading the code against Docket's spec suggests why: **Docket had a spec and Keeper didn't, so Keeper made up its own behavior and kept colliding with Docket's.**

| Area | Docket's spec says | Keeper does |
|---|---|---|
| Owner | `responsibleId` is a real user | Every item goes to `DOCKET_STUB_USER_ID`; the name the model found is dropped |
| Meeting date | `scheduledFor` is when the meeting happened | Uses `now()`. The model is never told the meeting date, so "next week" has nothing to anchor to |
| Confirmation | "Audit trail from transcript to **confirmed** action item" | Writes to Docket first, then says "React ✅ to confirm". No reaction handler exists |
| Topic types | Docket's enum is `Adhoc` / `Recurring` only | Keeper's prompt tells the model to use `Recurring` or `Discussion`, and the code defaults to `Discussion`. keeper-web shows a third vocabulary (Discussion/Informational/Skipped). In Feb, every topic Keeper created came back as `Adhoc` (Chat_003) |
| Carry-forward | Server-side carry-forward in `CreateMinutes` covers **Recurring topics only**. ADR-006 says a human-`Deferred` item is "carried forward to next meeting", but no Docket code does that for Adhoc topics | Keeper filled the gap: it finds human-Deferred items in the last finalized minutes and links new items by word overlap (≥2 shared words). **This is a spec gap, not just a Keeper bug:** nobody decided who carries human-deferred Adhoc items forward. In Session 3 the chain was patched by hand in Scalar. Keeper has never been shown to link items automatically |
| API spec drift | OpenAPI `ActionItemCreate` / `ActionItemUpdate` have no `sourceActionItemId` | Session 3 added it to the Docket code so Keeper could set it. The code is now ahead of the spec, with no ADR |
| Pre-creation gate | `POST /minutes` is refused while a draft exists in the series | Keeper never finalizes. In Session 3, Meeting 1 was deferred and finalized by hand before the second transcript could run. Meeting 2 is still a draft, so the next transcript will hit the gate |
| Finalization | Minutes get finalized; ADR-006 says Keeper handles the unresolved-items exception | Keeper never finalizes, so later carry-forward (which reads only *finalized* minutes) never triggers |
| Provenance | Keeper appends a `meeting`-phase note ("Extracted from transcript…") | No notes written |
| Absent owners | Keeper sets `assignedInAbsentia` | Not set |
| State | n/a | Series-selection replies are parked in an in-memory dict and lost on restart |
| Tests | Docket: 167 tests | Keeper: none. Every change was checked by hand |

The pattern: each hand test turned up one of these gaps, it got patched, and the patch exposed the next one. That's what happens when there are no acceptance criteria.

## 2a. What the February chats already said 🔎
From `C:\Projects\4Minitiz\ChatHistory` (Chat_001–003):
- **The product vision** (Chat_001, the conversation "outside with the dogs"): "Keeper, what's up today?" Keeper is the active agent you talk to, and Docket is the record. Capture is only half of it. Follow-up and briefing are the payoff (INT-002).
- **The adoption test** (Chat_003): an "in-meeting helper… otherwise no one that I work with will use this." Keeper has to be invisible during the meeting and useful after it.
- **Review flow**: the keeper-web plan includes a Submit Transcript page to "review before writing to Docket." Confirm-before-write was the intent all along.
- **Known open items at the end of Chat_003**: user resolution (`resolveUser()` stub), "Project Manager" stored as an owner (a role, not a person), `scheduledFor` = now, and a second-transcript carry-forward test.
- **Session 3** (Feb 27 evening, checkpoint saved as `ChatHistory/SessionCheckpoint_003.txt`): Keeper now auto-selects a single active series or asks which one; the word-overlap matcher was added; Docket was changed to accept `sourceActionItemId`. The chain rendered in item.html, **but Meeting 2's links were patched manually in Scalar**. The clean re-run (delete Meeting 2's draft, re-run Keeper, confirm the links are set automatically) is still outstanding.
- **Undocumented decisions from Session 3** (need ADRs): *series creation belongs to the calendar/scheduling flow, not the Slack transcript flow; Slack asks when context is missing*, and *captured transcripts as a Docket entity is a V2 item*.
- **The only saved transcript** is the "Bridge Project Kickoff" sample in Chat_003 (line ~2806). The second transcript isn't in the chat logs or the repo.

## 3. Proposed outcome ✍️ (draft for Jeff to edit)
When a transcript is given to Keeper:
1. Keeper proposes a set of commitments (owner, what, due date, topic), each with the transcript quote it came from.
2. A person reviews the proposal and confirms, edits or rejects each item **before** anything is written to Docket. *(See Q1.)*
3. Confirmed items land in the right series and minutes, with real owners, correct dates, provenance notes and absent-owner flags set.
4. The run leaves nothing half-done in Docket, even when something fails partway through.

## 4. Acceptance criteria (how we'll know it's done) ✍️
*Draft. Every criterion should be checkable by a test or an eval, not by eye.*
- [ ] Given the eval transcripts, extraction recall ≥ __% and precision ≥ __% against hand-labelled expected commitments. *(Jeff sets the bar.)*
- [ ] Relative dates resolve correctly against the meeting date for every date case in the eval set.
- [ ] Every written item has a real `responsibleId`, or is explicitly marked unresolved and shown to the reviewer. It never silently falls back to the stub user.
- [ ] Nothing is written to Docket before confirmation.
- [ ] Clean re-run: processing the second Bridge Project transcript links carried items automatically (no Scalar patching) and creates no duplicates.
- [ ] If Keeper restarts mid-conversation, it recovers or tells the user cleanly.
- [ ] `dotnet test` still green; Docket's API unchanged (or changed through an ADR).

## 5. Affected systems 🔎
- `src/keeper-portable/` (main change)
- `src/keeper-web/`: only if review happens there (Q1). Its README already plans a "Submit Transcript" page with review before write.
- `src/docket-azure/`: **should be untouched.** If a change looks necessary, stop and write an ADR.

## 6. Constraints ✍️ / 🔎
- Keeper uses Docket's public API only; no Keeper-specific endpoints in v1 (feature spec, ADR-002).
- Everything goes in the blog-friendly paper trail: intent → plan → CHANGELOG → ADRs.
- *Jeff: budget or time box? Model or cost limits per transcript?*

## 7. Out of scope (for this intent)
- Follow-up and reminders ("Keeper, what's up today?"). That's INT-002.
- The Teams/Azure Keeper, unless Q8 says otherwise.
- Email and calendar ingestion, engagement grouping (ADR-005 v2).

## 8. Open questions (resolve before planning)
1. **Where does confirmation happen?** In the Slack thread (buttons or Block Kit), in keeper-web's review page, or both? Is a "confirm all" fast path OK?
2. **Who is a user?** How should "Priya" in a transcript map to a Docket user: Slack user lookup, email, a manual alias table? What happens with an unknown name?
3. **Meeting date and attendees**: where do they come from? The Feb sample has a `Meeting:` / `Date:` header. Is that a format we require, or should Keeper also handle raw Teams/Zoom exports (VTT, speaker-labelled)?
4. **Carry-forward of human-deferred Adhoc items**: this is the core design gap. Options: (a) Docket carries every `Deferred` item forward server-side, not just Recurring topics (spec plus ADR-006 amendment); (b) Keeper proposes the links and the reviewer confirms them (the matcher becomes a suggestion); (c) both, with Docket owning the mechanics and Keeper owning the "is this the same commitment?" judgment. The topic-type vocabulary (`Adhoc`/`Recurring` vs `Discussion`) needs fixing either way.
5. **Who finalizes minutes, and when?** Keeper after confirmation, a human in keeper-web, or later?
6. **Eval set**: the Bridge Project Kickoff sample is recoverable from Chat_003. Do you still have the second transcript from Feb 27? Could anonymized versions of real meetings (e.g. the May–Nov 2025 weekly-then-daily series you described) be used, or should we write synthetic ones modelled on them?
7. **Firm commitment vs. vague intention**: ADR-004 describes extract → validate → structure → review. Is that multi-step design still wanted for Python, or is it one prompt plus human review for v1?
8. **Two-stack claim**: is the Azure Keeper still part of "finished"? If so, this intent should produce a stack-neutral Keeper spec that both implementations follow. If not, update ADR-001.
9. **What does "finished" mean for the project as a whole?** A demo you can blog about, a tool you use on client engagements, or something others can deploy?

---
*Next step once approved: Claude drafts `INT-001-plan.md` in plan mode (files to change, order, risks, how each acceptance criterion gets proven).*

# CLAUDE.md — Keeper / Docket

> DRAFT (2026-09-21). Lines marked **[Jeff: confirm]** are guesses or open decisions.
> Keep this file to about one page. Add a line to "Mistakes to avoid" each time Claude gets something wrong twice.

## What this repo is
- **Docket**: REST API that stores meeting commitments (MeetingSeries → Minutes → Topics → ActionItems, plus notes and carry-forward lineage). Keeper depends on Docket; Docket never depends on Keeper (ADR-002).
- **Keeper**: agent that reads transcripts, extracts commitments and writes them to Docket **through Docket's public API only**.
- **keeper-web**: browser client for reviewing commitments. Flask proxy plus plain HTML/HTMX. No build step.

## Source of truth (read in this order)
1. `docs/01-spec/docket-domain-model.md`: the authority. The OpenAPI spec is derived from it.
2. `docs/01-spec/docket-feature-spec.md` and `docket-openapi.yaml`
3. `docs/02-architecture/ADR-*.md`: decisions and why. Don't contradict an Accepted ADR. Propose an amendment instead.
4. `docs/04-intents/`: what we're building now, and why. **No Keeper work starts without an approved intent.**
5. Code last. If code and spec disagree, the spec wins until someone changes the spec on purpose.

## Actual layout (the README tree is out of date)
```
src/docket-azure/     .NET 9 Minimal API + EF Core + xUnit (Docket.sln)  ← the only Docket implementation
src/keeper-portable/  Python Slack Bolt agent, uses the Anthropic API (not OpenAI/Ollama as the README says)
src/keeper-web/       Flask proxy (server/) + HTML pages (src/ = wired, prototypes/ = design record)
src/core/, src/stack-azure/   README placeholders only
```

## Commands
| Task | Command | Where |
|---|---|---|
| Run Docket | `dotnet run --project src\Docket.Api` → https://localhost:57526, Scalar at `/scalar/v1` | `src/docket-azure` |
| Test Docket | `dotnet test` (167 tests at last count; must stay green) | `src/docket-azure` |
| Run Keeper (Slack) | `pip install -r requirements.txt flask` then `python run.py` (port 3000; ngrok forwards Slack events) | `src/keeper-portable` |
| Run keeper-web | `pip install -r requirements.txt` then `python app.py` → http://localhost:3001 | `src/keeper-web/server` |
| Test Keeper | **None yet.** See "Definition of done" | |

## Workflow (AI-native SDLC)
1. **Intent** (`docs/04-intents/INT-nnn-*.md`): Jeff writes and approves it. Claude may draft questions, not answers.
2. **Plan**: Claude works in plan mode and saves the plan next to the intent (`INT-nnn-plan.md`). Jeff approves before any code is written.
3. **Build** in small steps. After each step, run the relevant tests or evals and show the output.
4. **Record**: add a CHANGELOG entry (what actually happened), a new ADR if a decision was made, and a README status update.

## Definition of done (for any Keeper change)
- The extraction eval set passes (`src/keeper-portable/evals/` **[Jeff: confirm location]**) and the results are pasted into the PR or commit.
- `dotnet test` is still green if anything in Docket was touched.
- No behavior Docket's spec assigns to Keeper is silently skipped (see the list below).

## What Docket's spec expects Keeper to do (Keeper currently does none of these)
- Resolve `responsible_name` to a real Docket user. Today every item goes to `DOCKET_STUB_USER_ID`.
- Set `assignedInAbsentia` when the owner wasn't present (domain model, "Relationship to Keeper").
- Append a `meeting`-phase ActionItemNote with extraction provenance.
- Handle `UnresolvedNonRecurringItemsException` at finalization (ADR-006, Option A).
- Use the meeting's date, not `now()`, for `scheduledFor` and for resolving "next week".

## Mistakes to avoid
- Topic type is `Adhoc` or `Recurring`. Nothing else (see `TopicType.cs`). Keeper's prompt and default use `Discussion`, which is wrong.
- Carry-forward has two paths and only one is specified. Docket's `CreateMinutes` carries **Recurring** topics. Human-`Deferred` items on Adhoc topics are linked by Keeper's word-overlap matcher (`app.py::_match_deferred_item`), and no spec covers that. Don't extend either path until INT-001 Q4 is decided.
- `sourceActionItemId` on create/update exists in code but not in `docket-openapi.yaml`. Update the spec (domain model first) before relying on it further.
- `POST /minutes` is refused while a draft exists in the series (pre-creation gate). Minutes must be finalized or abandoned before the next transcript.
- Browser JS: never `new Date("YYYY-MM-DD")`, because it parses as UTC and shifts the day. Use the `parseLocal` pattern already in keeper-web.
- Don't tell users "React ✅ to confirm" unless a reaction handler exists. It doesn't yet.
- Don't keep conversational state only in memory (`_pending`). It's lost on restart.
- Never commit `.env` or `*.db`. `verify=False` is for dev only.
- Don't widen the Docket API for Keeper's convenience. There are no Keeper-specific endpoints in v1 (feature spec).
- Run git with `--no-optional-locks` from sandboxed or agent shells. A leftover `index.lock` blocks commits.

## Style
- Python 3.12, type hints, small functions. Keep `claude.py` (model I/O), `docket.py` (API client) and `app.py` (Slack wiring) separate.
- Prompts and output schemas are versioned files, not inline strings. **[Jeff: confirm]**
- C#: follow the existing Domain / Infrastructure / Api split. Business rules go in Domain.

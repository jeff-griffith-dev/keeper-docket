---
name: appwalk
description: >-
  Run persona-driven exploratory QA and Playwright test generation against web
  applications (especially Keeper / keeper-web) using @kubstack/appwalk. Use
  when the user asks to run Appwalk, test keeper-web with AI personas, check
  UI edge cases (timezones, mobile, keyboard accessibility, double-clicks,
  count math, error handling), or generate Playwright regression flows.
---

# Appwalk QA Runner

Run `@kubstack/appwalk` against `keeper-web` (or any target web app) to uncover
real UI/UX, accessibility, timezone, state-propagation, and input-validation
bugs, then triage findings cleanly against Docket's domain rules.

## Prerequisites & Safety Checklist

Before starting a walk against local Keeper / Docket:

1. **Confirm all three services are reachable** (do not run against an offline Docket):
   - Docket (`https://localhost:57526/health` for Azure stack, or `http://localhost:57528/health` for Portable stack)
   - Keeper (`http://127.0.0.1:3000/health` for Portable, or `http://127.0.0.1:3002/health` for Azure)
   - `keeper-web` (`http://127.0.0.1:3001/health`)
   - *Windows gotcha #1:* Use `http://127.0.0.1:3001/app/attention` (not `localhost`) to avoid ~2.5s IPv6 loopback latency.
   - *Windows gotcha #2:* If Docket Azure fails on startup with `Connection string keyword 'server' is not supported`, clear inherited `$env:ConnectionStrings__DefaultConnection` / `$env:SQLCONNSTR_DefaultConnection` before running `dotnet run`.
2. **Protect dev data and LLM budget:**
   - Read-only mode (default) blocks `POST`/`PUT`/`PATCH`/`DELETE` — useful for smoke checks, but real bug hunting needs `--allow-destructive`.
   - Before enabling destructive writes on local dev, **back up SQLite dev DBs** (`docket-dev.db` / `docket-portable-dev.db` and `keeper-staging.db`).
   - Always confirm the user owns or has permission to test any remote/staging URL before enabling writes, and prefix test data (e.g., `AW ...`) so it is easy to clean up.
   - Block `POST /keeper/proposals` in `safety.block` unless transcript extraction is explicitly in scope, so personas do not trigger extra Claude/Foundry extraction calls.
3. **Keep outputs out of git:** Write outputs to an external folder (e.g. `C:\Projects\4Minitiz\appwalk-trial\appwalk-output`) or `appwalk-output/` (gitignored).
4. **Ensure Playwright Chromium is installed (one-time):**
   ```powershell
   npx -y -p @kubstack/appwalk -- playwright install chromium
   ```

## Choosing a Mode

### Mode A — Autonomous CLI Multi-Persona Run (Best for repeatable QA sweeps)
Uses an LLM API key (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, or local Ollama).

- **Quickest way on Windows:** run the bundled helper script [scripts/run-keeper-appwalk.ps1](./scripts/run-keeper-appwalk.ps1):
  ```powershell
  # Read-only smoke check (noah)
  .\.agents\skills\appwalk\scripts\run-keeper-appwalk.ps1 -Suite smoke

  # Full 7-persona QA sweep (noah, audrey, theo, tara, mia, kai, freddie) with DB backup
  .\.agents\skills\appwalk\scripts\run-keeper-appwalk.ps1 -Suite qa -AllowDestructive -BackupDb
  ```
- **Or run directly with a YAML config** like [examples/keeper-qa.config.yaml](./examples/keeper-qa.config.yaml):
  ```powershell
  npx -y @kubstack/appwalk run --config .\.agents\skills\appwalk\examples\keeper-qa.config.yaml
  ```

### Mode B — Agent-Driven Chat Mode (Zero separate API key)
Run `npx -y @kubstack/appwalk chat <command>` where the active AI assistant decides each browser step and Appwalk executes, replays, and writes `report.html`.

1. Inspect live instructions if needed: `npx -y @kubstack/appwalk chat --help`
2. Prepare a walk (validates settings, starts nothing):
   ```powershell
   npx -y @kubstack/appwalk chat prepare '{"url":"http://127.0.0.1:3001/app/attention","runs":[{"persona":"noah"},{"persona":"theo"}],"safety":{"allowDestructive":true,"block":["http://127.0.0.1:3001/keeper/proposals"]}}'
   ```
3. Show the proposed setup to the user and wait for approval before starting.
4. Execute the walk (`start <walk-id>`, repeated `act <walk-id> ...`, `finish <walk-id>`). If the shell drops background processes between calls, run `start <walk-id> here` in a persistent session.

## Recommended Persona Suites for Keeper

See [references/personas.md](./references/personas.md) for the full 31-persona catalog and YAML options.

| Suite | Personas | What it catches |
|---|---|---|
| **Smoke (read-only)** | `noah` | Basic page loads, offline banners, dead links, missing headings |
| **Core QA (proven 7)** | `noah`, `audrey`, `theo`, `tara`, `mia`, `kai`, `freddie` | Count math, timezone/UTC drift, state propagation, mobile layout, keyboard focus, invalid dates, double-clicks |
| **Reliability & A11y** | `riley`, `blake`, `gabe`, `hana`, `sam` | Double-submit races, reload/back-button loss, 500/offline recovery, hover-only controls, screen-reader labels |

## Post-Run Triage & Verification

After Appwalk finishes, inspect `<output-dir>/report.json`, `<output-dir>/report.html`, and `<output-dir>/discovered.spec.ts`:

1. **Verify findings against code before fixing:**
   - Check `runtimeErrors` first (503/502 usually means a backend wasn't running, not a UI bug).
   - Separate **real UI bugs** (wrong date math, broken counts, silent errors, focus loss, double-submit) from **intentional Docket domain rules** (e.g., `409 MINUTES_FINALIZED` immutability, `409 UNRESOLVED_ITEMS` ADR-006 gate, `409 UNRESOLVED_DRAFTS_EXIST` pre-creation gate) where the right fix is clearer UI messaging rather than weakening domain invariants.
2. **Review generated Playwright tests (`discovered.spec.ts`) before running or keeping them:**
   - Watch for hardcoded live-DB counts (e.g., `'1 active · 3 archived'`) that break when data changes.
   - Check for over-redacted `test.fixme` blocks containing `[REDACTED]` where Appwalk mistook ordinary text for a secret.
   - Run confirmed tests with `npx playwright test discovered.spec.ts` (note: Appwalk writes tests without running them).
3. **Report back concisely:** Lead with confirmed bugs + exact repro steps, link `report.html`, mention any test data left behind (e.g., `AW*` series), and offer the generated Playwright suite.

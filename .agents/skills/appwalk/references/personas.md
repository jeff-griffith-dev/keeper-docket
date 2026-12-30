# Appwalk Reference — Personas & Configuration

## Built-in Personas (31)

### Everyday use — *Can people do what they came for?*
- `noah` (**Noah, the Newcomer**): First-time visitor taking the most direct, obvious path.
- `wade` (**Wade, the Wanderer**): Drifts into less visited corners, backtracks, changes approach mid-way.
- `clara` (**Clara, the Critic**): Visual consistency, readability, unclear icons, actions without visible feedback.
- `rosa` (**Rosa, the Regular**): Returning authenticated user checking saved history/drafts (needs login).

### Devices and accessibility — *Phone, keyboard, touch, screen reader*
- `mia` (**Mia, the Mobile Baseline**): Real phone profile (viewport, touch, overflow) + small phone and tablet sweep.
- `kai` (**Kai, the Keyboard-only**): Tab/Enter/Escape only — catches unreachable controls, focus traps, lost focus.
- `hana` (**Hana, the Hoverless**): Finds hover-only menus/actions unreachable on touch/keyboard.
- `sam` (**Sam, the Screen Reader User**): Navigates solely by accessible names, roles, headings, and announcements.

### Correctness — *Does the app compute and propagate state accurately?*
- `tara` (**Tara, the Tweaker**): Commits a choice, then changes it and checks whether downstream views update cleanly.
- `casey` (**Casey, the Canceller**): Exercises cancel/delete/remove/dismiss flows and checks cleanup everywhere.
- `della` (**Della, the Decliner**): Backs out of confirmation dialogs and verifies nothing was mutated anyway.
- `ezra` (**Ezra, the Exporter**): Triggers downloads/exports and compares file content against UI state.
- `audrey` (**Audrey, the Auditor**): Recomputes counts/totals independently and compares numbers across pages.
- `finn` (**Finn, the Finder**): Searches, filters, sorts, and pages lists checking for missing/duplicate rows.
- `theo` (**Theo, the Timekeeper**): Tests dates/times from `America/Los_Angeles` across midnight, DST, and month boundaries.
- `paige` (**Paige, the Proofreader**): Dead links, placeholder/contradictory copy, mismatched button labels.

### Input — *Bad, extreme, international, or duplicate values*
- `freddie` (**Freddie, the Form Breaker**): Empty fields, malformed dates, script/HTML/SQL-shaped strings.
- `max` (**Max, the Maximalist**): Very long text, large numbers, big lists checking overflow and truncation.
- `priya` (**Priya, the Polyglot**): Non-Latin scripts, RTL, diacritics, locale date/number formats.
- `dana` (**Dana, the Duplicator**): Submits near-duplicate/same values to test uniqueness checks.
- `uma` (**Uma, the Uploader**): Wrong file types, empty/damaged/oversized uploads.

### Access — *Auth and authorization boundaries*
- `owen` (**Owen, the Outsider**): Anonymous direct URL/API access checks.
- `iris` (**Iris, the ID Swapper**): IDOR / neighboring resource IDs / privilege escalation (needs login).
- `gail` (**Gail, the Gatecrasher**): Plan/quota/feature-gated routes directly (needs login).
- `eli` (**Eli, the Expirer**): Drops session cookie/token mid-flow to check recovery.
- `logan` (**Logan, the Locksmith**): Account lifecycle (signup, password change, logout, delete).

### Reliability — *Interruptions, rapid clicks, failures, latency*
- `blake` (**Blake, the Backtracker**): Back/forward/reload/deep-link mid-flow.
- `riley` (**Riley, the Rusher**): Rapid double-clicks and repeated submissions.
- `talia` (**Talia, the Two-Tabber**): Concurrent edits to the same record in two tabs.
- `gabe` (**Gabe, the Glitch**): Injects 500s, timeouts, offline drops, malformed responses.
- `lena` (**Lena, the Laggard**): Injects network latency to catch missing loading states and double submits.

## CLI Options & YAML Schema

Key CLI flags for `npx -y @kubstack/appwalk run <url>`:
- `--provider <anthropic|openai|gemini|ollama|grok>` and `--model <model>`
- `--persona <name>` / `--config <yaml-path>`
- `--scope <text>` and repeatable `--expect <text>` (requires `--scope`)
- `-n, --max-steps <number>` (default `25`)
- `--max-concurrent-personas <number>` (default `1`)
- `--allow-destructive` (lets `POST`/`PUT`/`PATCH`/`DELETE` through; URL rules still apply)
- `--safety-config <json-path>` (JSON `{ "allow": [], "block": [], "ignoreBlocked": [], "allowDestructive": true }`)
- `--response-variant-max <number>` (replays confirmed flows with mutated API responses)
- `--screenshots` / `--trace` (saves screenshots or Playwright `.zip` traces)
- `-o, --output <dir>` (default `./appwalk-output`)

YAML config skeleton:
```yaml
version: 1
url: http://127.0.0.1:3001/app/attention
provider: anthropic
model: claude-sonnet-4-6
output: ./appwalk-output
safety:
  allowDestructive: true
  block:
    - http://127.0.0.1:3001/keeper/proposals
runs:
  - name: Newcomer flow
    persona: noah
    maxSteps: 20
    scope: Explore What's New, Series, Minutes, and Item history
```

# 04-intents

The first artifact in the AI-native SDLC chain: **intent → plan → code → record**.

- One file per piece of work: `INT-nnn-short-name.md`
- The originator (Jeff) writes it in his own words. Claude may draft questions and pull in evidence.
- Status moves `Draft → Approved → Planned → Done` (or `Dropped`). Only an **Approved** intent gets a plan.
- The approved plan lives next to it as `INT-nnn-plan.md`.
- A decision made along the way becomes an ADR in `02-architecture/`, and the intent links to it.

ADRs record *why we chose X*. Intents record *what we're trying to get done, and how we'll know it's done*.
